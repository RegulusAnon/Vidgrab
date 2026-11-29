"""Download engine: a thin, well-behaved wrapper around yt-dlp (and gallery-dl).

This module has no web or CLI concerns. It is used by both the web job queue
(:mod:`vidgrab.jobs`) and the command line (:mod:`vidgrab.cli`).

Flow::

    probe(url)          -> MediaInfo        (metadata only, no download)
    download(url, dir)  -> DownloadResult   (files written to ``dir``)

yt-dlp is tried first. If it reports the URL as unsupported or without video
(e.g. an Instagram photo post) and gallery-dl recognizes the URL, gallery-dl is
used as a fallback.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from vidgrab.errors import ErrorCode, VidgrabError, classify, clean_message
from vidgrab.i18n import human_duration, human_size

log = logging.getLogger("vidgrab.downloader")

QUALITIES = ("best", "1080", "720", "480", "audio_mp3", "audio_m4a")
SUBTITLE_MODES = ("none", "embed", "file")
AUDIO_QUALITIES = {"audio_mp3": "mp3", "audio_m4a": "m4a"}

_JUNK_SUFFIXES = (".part", ".ytdl", ".temp", ".tmp", ".json", ".frag", ".part-Frag")


# --------------------------------------------------------------------------- #
# Data classes
# --------------------------------------------------------------------------- #
@dataclass
class DownloadOptions:
    """User choices + server limits for a single download."""

    quality: str = "best"
    subtitles: str = "none"
    playlist: bool = False
    max_playlist_items: int = 0  # 0 = unlimited
    max_filesize: int = 0  # bytes, 0 = unlimited
    max_duration: int = 0  # seconds, 0 = unlimited
    allow_adult: bool = True
    adult_confirmed: bool = False
    allow_live: bool = False
    subtitle_langs: list[str] = field(default_factory=lambda: ["pt.*", "en.*"])
    cookies_file: str = ""
    proxy: str = ""
    socket_timeout: int = 30
    enable_gallery_dl: bool = True

    def __post_init__(self) -> None:
        if self.quality not in QUALITIES:
            raise ValueError(f"quality must be one of {QUALITIES}")
        if self.subtitles not in SUBTITLE_MODES:
            raise ValueError(f"subtitles must be one of {SUBTITLE_MODES}")

    @property
    def audio_only(self) -> bool:
        return self.quality in AUDIO_QUALITIES


@dataclass
class ProgressUpdate:
    status: str  # "fetching" | "downloading" | "processing"
    percent: float | None = None
    downloaded_bytes: int | None = None
    total_bytes: int | None = None
    speed: float | None = None
    eta: int | None = None
    item_index: int = 1
    item_count: int = 1
    title: str | None = None
    thumbnail: str | None = None
    message: str | None = None


@dataclass
class MediaInfo:
    title: str
    url: str
    thumbnail: str | None = None
    duration: float | None = None
    uploader: str | None = None
    extractor: str | None = None
    is_playlist: bool = False
    entry_count: int | None = None
    age_limit: int = 0
    is_live: bool = False
    backend: str = "yt-dlp"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DownloadResult:
    files: list[Path]
    title: str | None = None
    thumbnail: str | None = None
    total_items: int = 1
    failed_items: int = 0
    backend: str = "yt-dlp"
    warnings: list[str] = field(default_factory=list)


ProgressCallback = Callable[[ProgressUpdate], None]


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def js_runtime_available() -> str | None:
    """Return the JavaScript runtime yt-dlp can use for YouTube (deno/node), if any."""
    for name in ("deno", "node"):
        if shutil.which(name):
            return name
    return None


def gallerydl_supports(url: str) -> bool:
    try:
        from gallery_dl import extractor
    except ImportError:
        return False
    try:
        return extractor.find(url) is not None
    except Exception:  # noqa: BLE001
        return False


def format_selector(quality: str) -> str:
    """yt-dlp format selector for a quality preset.

    Height-limited presets fall back to the best available format when a site
    exposes no height information (common outside the big platforms).
    """
    if quality == "audio_mp3":
        return "ba/b"
    if quality == "audio_m4a":
        return "ba[ext=m4a]/ba/b"
    if quality == "best":
        return "bv*+ba/b"
    height = int(quality)
    return f"bv*[height<={height}]+ba/b[height<={height}]/bv*+ba/b"


def collect_files(out_dir: Path) -> list[Path]:
    """Finished media files in ``out_dir`` (temporary/partial files excluded)."""
    if not out_dir.exists():
        return []
    files = []
    for path in sorted(out_dir.rglob("*")):
        rel = path.relative_to(out_dir)
        if not path.is_file() or any(part.startswith(".") for part in rel.parts):
            continue
        if path.name.endswith(_JUNK_SUFFIXES):
            continue
        files.append(path)
    return files


class _CollectingLogger:
    """yt-dlp logger that keeps recent messages so errors can be classified later."""

    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.messages: deque[str] = deque(maxlen=100)

    def debug(self, msg: str) -> None:
        if msg.startswith("[debug] "):
            return
        self.messages.append(msg)
        log.debug(msg)

    def info(self, msg: str) -> None:
        self.messages.append(msg)
        log.debug(msg)

    def warning(self, msg: str) -> None:
        text = clean_message(msg)
        self.warnings.append(text)
        log.info("yt-dlp warning: %s", text)

    def error(self, msg: str) -> None:
        text = clean_message(msg)
        self.errors.append(text)
        log.info("yt-dlp error: %s", text)


def _thumbnail(info: dict[str, Any]) -> str | None:
    if info.get("thumbnail"):
        return str(info["thumbnail"])
    thumbs = info.get("thumbnails") or []
    for thumb in reversed(thumbs):
        if isinstance(thumb, dict) and thumb.get("url"):
            return str(thumb["url"])
    for entry in info.get("entries") or []:
        if isinstance(entry, dict):
            found = _thumbnail(entry)
            if found:
                return found
    return None


# --------------------------------------------------------------------------- #
# yt-dlp options
# --------------------------------------------------------------------------- #
def build_ydl_opts(opts: DownloadOptions, out_dir: Path) -> dict[str, Any]:
    """Build the yt-dlp parameter dict for a download (hooks are added by the caller)."""
    template = "%(title).150B [%(id)s].%(ext)s"
    if opts.playlist:
        # "001 - Title [id].mp4" for playlist items, plain "Title [id].mp4" otherwise.
        template = "%(playlist_autonumber&{:03d} - |)s" + template

    params: dict[str, Any] = {
        "outtmpl": {"default": template},
        "paths": {"home": str(out_dir), "temp": str(out_dir / ".tmp")},
        "windowsfilenames": True,
        "trim_file_name": 180,
        "format": format_selector(opts.quality),
        "noplaylist": not opts.playlist,
        "ignoreerrors": "only_download" if opts.playlist else False,
        "quiet": True,
        "noprogress": True,
        "color": "no_color",
        "overwrites": True,
        "updatetime": False,
        "retries": 5,
        "fragment_retries": 10,
        "concurrent_fragment_downloads": 4,
        "socket_timeout": opts.socket_timeout,
        "js_runtimes": {"deno": {}, "node": {}},
        "postprocessors": [],
    }
    if opts.playlist and opts.max_playlist_items:
        params["playlistend"] = opts.max_playlist_items
    if opts.max_filesize:
        params["max_filesize"] = opts.max_filesize
    if opts.cookies_file:
        params["cookiefile"] = opts.cookies_file
    if opts.proxy:
        params["proxy"] = opts.proxy

    pps: list[dict[str, Any]] = params["postprocessors"]
    if opts.audio_only:
        codec = AUDIO_QUALITIES[opts.quality]
        pps.append({"key": "FFmpegExtractAudio", "preferredcodec": codec, "preferredquality": "192"})
        pps.append({"key": "FFmpegMetadata", "add_metadata": True})
        params["writethumbnail"] = True
        pps.append({"key": "EmbedThumbnail", "already_have_thumbnail": False})
    else:
        # Prefer the highest resolution, and at equal resolution prefer H.264/AAC
        # so the resulting MP4 plays everywhere (phones, TVs, QuickTime...).
        params["format_sort"] = ["res", "vcodec:h264", "acodec:aac"]
        params["merge_output_format"] = "mp4"
        pps.append({"key": "FFmpegMetadata", "add_metadata": True})

    if opts.subtitles != "none":
        params["writesubtitles"] = True
        params["writeautomaticsub"] = True
        params["subtitleslangs"] = list(opts.subtitle_langs) or ["all"]
        if opts.subtitles == "embed" and not opts.audio_only:
            pps.append({"key": "FFmpegEmbedSubtitle", "already_have_subtitle": False})
        else:
            pps.append({"key": "FFmpegSubtitlesConvertor", "format": "srt", "when": "before_dl"})
    return params


# --------------------------------------------------------------------------- #
# Downloader
# --------------------------------------------------------------------------- #
class Downloader:
    """Stateless download engine; safe to share between threads."""

    # ---- metadata --------------------------------------------------------- #
    def probe(self, url: str, opts: DownloadOptions | None = None) -> MediaInfo:
        """Fetch metadata without downloading."""
        from yt_dlp import YoutubeDL
        from yt_dlp.utils import DownloadError, ExtractorError

        opts = opts or DownloadOptions()
        logger = _CollectingLogger()
        params: dict[str, Any] = {
            "quiet": True,
            "skip_download": True,
            "noplaylist": not opts.playlist,
            "extract_flat": "in_playlist",
            "logger": logger,
            "color": "no_color",
            "socket_timeout": opts.socket_timeout,
            "js_runtimes": {"deno": {}, "node": {}},
        }
        if opts.max_playlist_items:
            params["playlistend"] = opts.max_playlist_items
        if opts.cookies_file:
            params["cookiefile"] = opts.cookies_file
        if opts.proxy:
            params["proxy"] = opts.proxy
        try:
            with YoutubeDL(params) as ydl:
                info = ydl.sanitize_info(ydl.extract_info(url, download=False))
        except (DownloadError, ExtractorError) as exc:
            code = classify(exc)
            if (
                code in (ErrorCode.UNSUPPORTED, ErrorCode.NO_MEDIA)
                and opts.enable_gallery_dl
                and gallerydl_supports(url)
            ):
                return MediaInfo(title=url, url=url, backend="gallery-dl")
            raise VidgrabError(code, clean_message(str(exc))) from exc

        is_playlist = info.get("_type") in ("playlist", "multi_video")
        entries = [e for e in (info.get("entries") or []) if e]
        return MediaInfo(
            title=info.get("title") or info.get("id") or url,
            url=info.get("webpage_url") or url,
            thumbnail=_thumbnail(info),
            duration=info.get("duration"),
            uploader=info.get("uploader") or info.get("channel"),
            extractor=info.get("extractor_key") or info.get("extractor"),
            is_playlist=is_playlist,
            entry_count=(info.get("playlist_count") or len(entries)) if is_playlist else None,
            age_limit=int(info.get("age_limit") or 0),
            is_live=bool(info.get("is_live")) or info.get("live_status") in ("is_live", "is_upcoming"),
        )

    # ---- download --------------------------------------------------------- #
    def download(
        self,
        url: str,
        out_dir: Path,
        opts: DownloadOptions,
        on_progress: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> DownloadResult:
        """Download ``url`` into ``out_dir``. Raises :class:`VidgrabError` on failure."""
        out_dir.mkdir(parents=True, exist_ok=True)
        cancel = cancel_event or threading.Event()
        emit = on_progress or (lambda _update: None)
        emit(ProgressUpdate(status="fetching"))
        try:
            return self._download_ytdlp(url, out_dir, opts, emit, cancel)
        except VidgrabError as exc:
            if (
                exc.code in (ErrorCode.UNSUPPORTED, ErrorCode.NO_MEDIA)
                and opts.enable_gallery_dl
                and not opts.audio_only
                and gallerydl_supports(url)
            ):
                log.info("yt-dlp could not handle %s (%s); trying gallery-dl", url, exc.code.value)
                return self._download_gallerydl(url, out_dir, opts, emit, cancel)
            raise

    def _download_ytdlp(
        self,
        url: str,
        out_dir: Path,
        opts: DownloadOptions,
        emit: ProgressCallback,
        cancel: threading.Event,
    ) -> DownloadResult:
        from yt_dlp import YoutubeDL
        from yt_dlp.utils import DownloadCancelled, DownloadError, ExtractorError

        if not ffmpeg_available():
            raise VidgrabError(ErrorCode.FFMPEG_MISSING)

        logger = _CollectingLogger()
        rejections: list[tuple[ErrorCode, str]] = []
        state: dict[str, Any] = {"item": None, "files": [], "title": None, "thumb": None}

        def match_filter(info: dict[str, Any], *, incomplete: bool) -> str | None:
            if cancel.is_set():
                raise DownloadCancelled("cancelled by user")
            title = info.get("title") or info.get("id") or "?"
            if not opts.allow_live and (info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming")):
                rejections.append((ErrorCode.LIVE, title))
                return f"{title}: live stream"
            if int(info.get("age_limit") or 0) >= 18:
                if not opts.allow_adult:
                    rejections.append((ErrorCode.ADULT_DISABLED, title))
                    return f"{title}: adult content disabled"
                if not opts.adult_confirmed:
                    rejections.append((ErrorCode.ADULT_CONFIRMATION_REQUIRED, title))
                    return f"{title}: adult confirmation required"
            duration = info.get("duration")
            if opts.max_duration and duration and duration > opts.max_duration:
                rejections.append((ErrorCode.TOO_LONG, human_duration(opts.max_duration)))
                return f"{title}: too long"
            if not incomplete and opts.max_filesize:
                formats = info.get("requested_formats") or [info]
                size = sum((f.get("filesize") or f.get("filesize_approx") or 0) for f in formats)
                if size > opts.max_filesize:
                    rejections.append((ErrorCode.TOO_LARGE, human_size(opts.max_filesize)))
                    return f"{title}: too large"
            return None

        def progress_hook(d: dict[str, Any]) -> None:
            if cancel.is_set():
                raise DownloadCancelled("cancelled by user")
            info = d.get("info_dict") or {}
            index = int(info.get("playlist_autonumber") or info.get("playlist_index") or 1)
            count = int(info.get("n_entries") or info.get("playlist_count") or 1)
            if opts.max_playlist_items and opts.playlist:
                count = min(count, opts.max_playlist_items)
            count = max(count, index)
            if state["item"] != index:
                state["item"], state["files"] = index, []
            filename = d.get("tmpfilename") or d.get("filename")
            if filename and filename not in state["files"]:
                state["files"].append(filename)
            phases = max(1, len(info.get("requested_formats") or []))
            phase = min(len(state["files"]), phases) - 1 if state["files"] else 0

            downloaded = d.get("downloaded_bytes")
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if d.get("status") == "finished":
                fraction = 1.0
            elif total and downloaded is not None:
                fraction = min(1.0, downloaded / total)
            elif d.get("fragment_count"):
                fraction = min(1.0, (d.get("fragment_index") or 0) / d["fragment_count"])
            else:
                fraction = 0.0
            item_fraction = (phase + fraction) / phases
            percent = ((index - 1) + item_fraction) / count * 100
            state["title"] = info.get("title") or state["title"]
            state["thumb"] = info.get("thumbnail") or state["thumb"]
            emit(
                ProgressUpdate(
                    status="downloading",
                    percent=round(min(percent, 99.9), 1),
                    downloaded_bytes=downloaded,
                    total_bytes=int(total) if total else None,
                    speed=d.get("speed"),
                    eta=int(d["eta"]) if d.get("eta") is not None else None,
                    item_index=index,
                    item_count=count,
                    title=state["title"],
                    thumbnail=state["thumb"],
                )
            )

        def postprocessor_hook(d: dict[str, Any]) -> None:
            if cancel.is_set():
                raise DownloadCancelled("cancelled by user")
            if d.get("status") == "started" and d.get("postprocessor") not in ("MoveFiles",):
                info = d.get("info_dict") or {}
                emit(
                    ProgressUpdate(
                        status="processing",
                        percent=None,
                        item_index=int(info.get("playlist_autonumber") or 1),
                        item_count=int(info.get("n_entries") or 1),
                        title=info.get("title"),
                        thumbnail=info.get("thumbnail"),
                        message=d.get("postprocessor"),
                    )
                )

        params = build_ydl_opts(opts, out_dir)
        params.update(
            logger=logger,
            match_filter=match_filter,
            progress_hooks=[progress_hook],
            postprocessor_hooks=[postprocessor_hook],
        )

        info: dict[str, Any] | None = None
        try:
            with YoutubeDL(params) as ydl:
                info = ydl.extract_info(url, download=True)
        except DownloadCancelled as exc:
            raise VidgrabError(ErrorCode.CANCELLED) from exc
        except (DownloadError, ExtractorError) as exc:
            if cancel.is_set():
                raise VidgrabError(ErrorCode.CANCELLED) from exc
            if rejections:
                raise VidgrabError(*rejections[0]) from exc
            raise VidgrabError(classify(exc), clean_message(str(exc))) from exc
        if cancel.is_set():
            raise VidgrabError(ErrorCode.CANCELLED)

        files = collect_files(out_dir)
        info = info or {}
        entries = info.get("entries")
        total_items = len(list(entries)) if entries is not None else 1
        if not files:
            if rejections:
                raise VidgrabError(*rejections[0])
            if logger.errors:
                raise VidgrabError(classify(logger.errors[-1]), logger.errors[-1])
            if any("max-filesize" in m for m in logger.messages):
                raise VidgrabError(ErrorCode.TOO_LARGE, human_size(opts.max_filesize))
            raise VidgrabError(ErrorCode.NO_MEDIA)

        failed = min(total_items, len(logger.errors) + len(rejections)) if total_items > 1 else 0
        return DownloadResult(
            files=files,
            title=info.get("title") or state["title"],
            thumbnail=_thumbnail(info) or state["thumb"],
            total_items=max(total_items, 1),
            failed_items=failed,
            backend="yt-dlp",
            warnings=logger.errors[-5:],
        )

    def _download_gallerydl(
        self,
        url: str,
        out_dir: Path,
        opts: DownloadOptions,
        emit: ProgressCallback,
        cancel: threading.Event,
    ) -> DownloadResult:
        cmd = [sys.executable, "-m", "gallery_dl", "--directory", str(out_dir), "--no-mtime", "--no-part"]
        if opts.max_playlist_items:
            cmd += ["--range", f"1-{opts.max_playlist_items}"]
        if opts.max_filesize:
            cmd += ["--filesize-max", str(opts.max_filesize)]
        if opts.cookies_file:
            cmd += ["--cookies", opts.cookies_file]
        if opts.proxy:
            cmd += ["--proxy", opts.proxy]
        cmd += ["--http-timeout", str(opts.socket_timeout), "--", url]

        emit(ProgressUpdate(status="downloading", percent=None, message="gallery-dl"))
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace"
        )

        def watch_cancel() -> None:
            while proc.poll() is None:
                if cancel.wait(0.5):
                    proc.kill()
                    return

        threading.Thread(target=watch_cancel, daemon=True).start()
        stderr_tail: deque[str] = deque(maxlen=20)

        def drain_stderr() -> None:
            assert proc.stderr is not None
            for line in proc.stderr:
                stderr_tail.append(line.strip())

        stderr_thread = threading.Thread(target=drain_stderr, daemon=True)
        stderr_thread.start()

        count = 0
        assert proc.stdout is not None
        for line in proc.stdout:
            line = line.strip()
            if line and not line.startswith("#"):
                count += 1
                emit(
                    ProgressUpdate(
                        status="downloading", percent=None, item_index=count, item_count=count, message=Path(line).name
                    )
                )
        try:
            proc.wait(timeout=3600)
        except subprocess.TimeoutExpired:
            proc.kill()
        stderr_thread.join(timeout=5)

        if cancel.is_set():
            raise VidgrabError(ErrorCode.CANCELLED)
        files = collect_files(out_dir)
        if not files:
            text = "\n".join(stderr_tail)
            code = classify(text) if text else ErrorCode.NO_MEDIA
            raise VidgrabError(code if code != ErrorCode.UNKNOWN else ErrorCode.NO_MEDIA, clean_message(text))
        title = files[0].stem if len(files) == 1 else f"{len(files)} files"
        return DownloadResult(files=files, title=title, total_items=len(files), backend="gallery-dl")
