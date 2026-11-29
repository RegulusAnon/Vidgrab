"""FastAPI application: JSON API + static single-page UI.

API overview (all JSON, see README for details)::

    GET    /api/health                 liveness + dependency check
    GET    /api/config                 public settings used by the UI
    POST   /api/detect                 {urls}            -> platform per URL (offline)
    POST   /api/info                   {url, playlist}   -> metadata (title, thumbnail...)
    POST   /api/jobs                   {urls, quality, subtitles, playlist, adult_confirmed}
    GET    /api/jobs/{id}              job state
    GET    /api/jobs/{id}/events       Server-Sent Events stream of job state
    POST   /api/jobs/{id}/cancel       cancel a running job
    DELETE /api/jobs/{id}              cancel + delete files
    GET    /api/jobs/{id}/file         the file (or a ZIP when there are several)
    GET    /api/jobs/{id}/files/{n}    one specific file
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib import resources
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from vidgrab import __version__
from vidgrab.config import Settings
from vidgrab.downloader import (
    QUALITIES,
    SUBTITLE_MODES,
    Downloader,
    DownloadOptions,
    ffmpeg_available,
    js_runtime_available,
)
from vidgrab.errors import ErrorCode, VidgrabError
from vidgrab.i18n import normalize_lang
from vidgrab.jobs import Job, JobManager, describe_error
from vidgrab.netguard import validate_url
from vidgrab.platforms import detect
from vidgrab.ratelimit import RateLimiter

log = logging.getLogger("vidgrab.web")

STATIC_DIR = Path(str(resources.files("vidgrab.web") / "static"))

_HTTP_STATUS: dict[ErrorCode, int] = {
    ErrorCode.INVALID_URL: 400,
    ErrorCode.BLOCKED_URL: 400,
    ErrorCode.TOO_MANY_URLS: 400,
    ErrorCode.PLAYLISTS_DISABLED: 400,
    ErrorCode.UNAUTHORIZED: 401,
    ErrorCode.ADULT_DISABLED: 403,
    ErrorCode.ADULT_CONFIRMATION_REQUIRED: 403,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.EXPIRED: 410,
    ErrorCode.RATE_LIMITED: 429,
    ErrorCode.TOO_MANY_ACTIVE: 429,
    ErrorCode.QUEUE_FULL: 503,
    ErrorCode.DISK_FULL: 507,
}


# --------------------------------------------------------------------------- #
# Request models
# --------------------------------------------------------------------------- #
Quality = Literal["best", "1080", "720", "480", "audio_mp3", "audio_m4a"]
SubtitleMode = Literal["none", "embed", "file"]
assert set(QUALITIES) == set(Quality.__args__) and set(SUBTITLE_MODES) == set(SubtitleMode.__args__)  # type: ignore[attr-defined]


class DetectRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=100)


class InfoRequest(BaseModel):
    url: str = Field(min_length=1, max_length=4096)
    playlist: bool = False


class JobsRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=100)
    quality: Quality = "best"
    subtitles: SubtitleMode = "none"
    playlist: bool = False
    adult_confirmed: bool = False


# --------------------------------------------------------------------------- #
# App factory
# --------------------------------------------------------------------------- #
def create_app(settings: Settings | None = None, downloader: Downloader | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    manager = JobManager(settings, downloader)
    jobs_limiter = RateLimiter(*settings.rate_limit_jobs)
    info_limiter = RateLimiter(*settings.rate_limit_info)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        manager.start()
        if not ffmpeg_available():
            log.warning("ffmpeg/ffprobe not found: merging and audio conversion will fail")
        if not js_runtime_available():
            log.warning("No JavaScript runtime (deno/node) found: YouTube downloads may fail")
        if not settings.access_token:
            log.info("No VIDGRAB_ACCESS_TOKEN set: the instance is open to anyone who can reach it")
        yield
        manager.shutdown()

    app = FastAPI(
        title="VidGrab",
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.settings = settings
    app.state.manager = manager

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST", "DELETE"],
            allow_headers=["Content-Type", "X-Access-Token"],
        )

    # ---- helpers ------------------------------------------------------- #
    def lang_of(request: Request) -> str:
        return normalize_lang(
            request.query_params.get("lang") or request.headers.get("accept-language"), settings.default_lang
        )

    def client_ip(request: Request) -> str:
        if settings.trust_proxy_headers:
            forwarded = request.headers.get("x-forwarded-for")
            if forwarded:
                return forwarded.split(",")[0].strip()
            real_ip = request.headers.get("x-real-ip")
            if real_ip:
                return real_ip.strip()
        return request.client.host if request.client else "unknown"

    def error_body(code: ErrorCode, lang: str, detail: str = "", **extra: Any) -> dict[str, Any]:
        return {
            "error": {"code": code.value, "message": describe_error(code, lang, settings, **extra), "detail": detail}
        }

    def error_response(request: Request, exc: VidgrabError, **extra: Any) -> JSONResponse:
        headers = {"Retry-After": str(extra["retry_after"])} if "retry_after" in extra else None
        return JSONResponse(
            error_body(exc.code, lang_of(request), exc.detail, **extra),
            status_code=_HTTP_STATUS.get(exc.code, 422),
            headers=headers,
        )

    async def require_token(request: Request) -> None:
        if not settings.access_token:
            return
        supplied = request.headers.get("x-access-token") or request.query_params.get("token") or ""
        if not hmac.compare_digest(supplied.encode(), settings.access_token.encode()):
            raise VidgrabError(ErrorCode.UNAUTHORIZED)

    def get_job(job_id: str) -> Job:
        job = manager.get(job_id)
        if job is None:
            raise VidgrabError(ErrorCode.NOT_FOUND)
        return job

    @app.exception_handler(VidgrabError)
    async def _vidgrab_error_handler(request: Request, exc: VidgrabError) -> JSONResponse:
        return error_response(request, exc)

    @app.middleware("http")
    async def security_headers(request: Request, call_next: Any) -> Any:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        if not request.url.path.startswith("/api/docs"):
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; img-src 'self' https: data:; style-src 'self'; script-src 'self'; "
                "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            )
        return response

    auth = [Depends(require_token)]

    # ---- meta ---------------------------------------------------------- #
    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        import yt_dlp

        return {
            "status": "ok",
            "version": __version__,
            "yt_dlp": yt_dlp.version.__version__,
            "ffmpeg": ffmpeg_available(),
            "js_runtime": js_runtime_available(),
            "active_jobs": manager.active_count(),
        }

    @app.get("/api/config")
    async def public_config() -> dict[str, Any]:
        return {
            "version": __version__,
            "auth_required": bool(settings.access_token),
            "allow_adult": settings.allow_adult,
            "allow_playlists": settings.allow_playlists,
            "max_urls_per_request": settings.max_urls_per_request,
            "max_playlist_items": settings.max_playlist_items,
            "max_filesize": settings.max_filesize,
            "max_duration": settings.max_duration,
            "file_ttl_minutes": settings.file_ttl_minutes,
            "qualities": list(QUALITIES),
            "subtitle_modes": list(SUBTITLE_MODES),
            "default_lang": settings.default_lang,
        }

    @app.get("/api/auth/check", dependencies=auth)
    async def auth_check() -> dict[str, bool]:
        return {"ok": True}

    # ---- detection & metadata ----------------------------------------- #
    @app.post("/api/detect", dependencies=auth)
    async def detect_platforms(body: DetectRequest) -> dict[str, Any]:
        results = []
        for raw in body.urls[:100]:
            raw = raw.strip()
            if not raw:
                continue
            try:
                url = validate_url(raw, block_private=False)
            except VidgrabError:
                results.append({"url": raw, "valid": False, "platform": None})
                continue
            results.append({"url": raw, "valid": True, "platform": detect(url).to_dict()})
        return {"results": results}

    @app.post("/api/info", dependencies=auth)
    async def info(body: InfoRequest, request: Request) -> Any:
        allowed, retry_after = info_limiter.hit(client_ip(request))
        if not allowed:
            return error_response(request, VidgrabError(ErrorCode.RATE_LIMITED), retry_after=retry_after)
        url = await run_in_threadpool(validate_url, body.url, block_private=settings.block_private_networks)
        platform = detect(url)
        if platform.adult and not settings.allow_adult:
            raise VidgrabError(ErrorCode.ADULT_DISABLED)
        opts = _options_from(settings, playlist=body.playlist and settings.allow_playlists)
        media = await run_in_threadpool(manager.downloader.probe, url, opts)
        data = media.to_dict()
        data["platform"] = platform.to_dict()
        data["adult"] = platform.adult or media.age_limit >= 18
        return data

    # ---- jobs ---------------------------------------------------------- #
    @app.post("/api/jobs", dependencies=auth, status_code=202)
    async def create_jobs(body: JobsRequest, request: Request) -> Any:
        lang = lang_of(request)
        urls = [u.strip() for u in body.urls if u.strip()]
        if not urls:
            raise VidgrabError(ErrorCode.INVALID_URL)
        if len(urls) > settings.max_urls_per_request:
            raise VidgrabError(ErrorCode.TOO_MANY_URLS)
        if body.playlist and not settings.allow_playlists:
            raise VidgrabError(ErrorCode.PLAYLISTS_DISABLED)
        ip = client_ip(request)
        allowed, retry_after = jobs_limiter.hit(ip, cost=len(urls))
        if not allowed:
            return error_response(request, VidgrabError(ErrorCode.RATE_LIMITED), retry_after=retry_after)

        results: list[dict[str, Any]] = []
        for raw in urls:
            try:
                url = await run_in_threadpool(validate_url, raw, block_private=settings.block_private_networks)
                platform = detect(url)
                if platform.adult:
                    if not settings.allow_adult:
                        raise VidgrabError(ErrorCode.ADULT_DISABLED)
                    if not body.adult_confirmed:
                        raise VidgrabError(ErrorCode.ADULT_CONFIRMATION_REQUIRED)
                opts = _options_from(
                    settings,
                    quality=body.quality,
                    subtitles=body.subtitles,
                    playlist=body.playlist,
                    adult_confirmed=body.adult_confirmed,
                )
                job = manager.submit(url, opts, platform, ip)
                results.append({"url": raw, "job": job.to_dict(lang, settings)})
            except VidgrabError as exc:
                results.append({"url": raw, **error_body(exc.code, lang, exc.detail)})
        return {"results": results}

    @app.get("/api/jobs/{job_id}", dependencies=auth)
    async def job_state(job_id: str, request: Request) -> dict[str, Any]:
        return get_job(job_id).to_dict(lang_of(request), settings)

    @app.get("/api/jobs/{job_id}/events", dependencies=auth)
    async def job_events(job_id: str, request: Request) -> StreamingResponse:
        job = get_job(job_id)
        lang = lang_of(request)

        async def stream() -> AsyncIterator[str]:
            last_version = -1
            last_sent = time.monotonic()
            yield "retry: 2000\n\n"
            while True:
                if await request.is_disconnected():
                    return
                if job.version != last_version:
                    last_version = job.version
                    last_sent = time.monotonic()
                    yield f"data: {json.dumps(job.to_dict(lang, settings))}\n\n"
                    if job.terminal:
                        yield "event: end\ndata: {}\n\n"
                        return
                elif time.monotonic() - last_sent > 15:
                    last_sent = time.monotonic()
                    yield ": keep-alive\n\n"
                await asyncio.sleep(0.4)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/jobs/{job_id}/cancel", dependencies=auth)
    async def cancel_job(job_id: str, request: Request) -> dict[str, Any]:
        get_job(job_id)
        job = manager.cancel(job_id)
        assert job is not None
        return job.to_dict(lang_of(request), settings)

    @app.delete("/api/jobs/{job_id}", dependencies=auth)
    async def delete_job(job_id: str) -> dict[str, bool]:
        get_job(job_id)
        await run_in_threadpool(manager.remove, job_id)
        return {"deleted": True}

    def _send(job: Job, path: Path) -> FileResponse:
        cleanup = BackgroundTask(manager.expire_files, job) if settings.delete_after_download else None
        return FileResponse(path, filename=path.name, media_type="application/octet-stream", background=cleanup)

    @app.get("/api/jobs/{job_id}/file", dependencies=auth)
    async def job_file(job_id: str) -> FileResponse:
        job = get_job(job_id)
        path = await run_in_threadpool(manager.primary_file, job)
        return _send(job, path)

    @app.get("/api/jobs/{job_id}/files/{index}", dependencies=auth)
    async def job_file_by_index(job_id: str, index: int) -> FileResponse:
        job = get_job(job_id)
        path = manager.file(job, index)
        return _send(job, path)

    # ---- UI ------------------------------------------------------------ #
    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


def _options_from(settings: Settings, **overrides: Any) -> DownloadOptions:
    """Server-side :class:`DownloadOptions` with all configured limits applied."""
    return DownloadOptions(
        max_playlist_items=settings.max_playlist_items,
        max_filesize=settings.max_filesize,
        max_duration=settings.max_duration,
        allow_adult=settings.allow_adult,
        allow_live=settings.allow_live,
        subtitle_langs=settings.subtitle_langs,
        cookies_file=settings.cookies_file,
        proxy=settings.proxy,
        socket_timeout=settings.socket_timeout,
        enable_gallery_dl=settings.enable_gallery_dl,
        **overrides,
    )
