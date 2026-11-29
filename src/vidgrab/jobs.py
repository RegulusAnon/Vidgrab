"""In-memory job queue for the web server.

Each download is a :class:`Job` executed by a bounded thread pool. Files live
in a per-job temporary directory and are deleted automatically after
``file_ttl_minutes`` (or right after the download, if configured). Nothing is
persisted: restarting the server wipes all jobs and files.

Because state is in memory, run the web server with a **single worker
process** (the default). Concurrency comes from the thread pool.
"""

from __future__ import annotations

import logging
import re
import shutil
import threading
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from vidgrab.config import Settings
from vidgrab.downloader import Downloader, DownloadOptions, ProgressUpdate
from vidgrab.errors import ErrorCode, VidgrabError
from vidgrab.i18n import human_duration, human_size, translate
from vidgrab.platforms import Platform

log = logging.getLogger("vidgrab.jobs")


class JobStatus(str, Enum):
    QUEUED = "queued"
    FETCHING = "fetching"
    DOWNLOADING = "downloading"
    PROCESSING = "processing"
    DONE = "done"
    ERROR = "error"
    CANCELLED = "cancelled"


TERMINAL = {JobStatus.DONE, JobStatus.ERROR, JobStatus.CANCELLED}


def describe_error(code: ErrorCode, lang: str, settings: Settings, **extra: Any) -> str:
    """Translated, user-friendly message for an error code, with limits filled in."""
    params: dict[str, Any] = {"limit": "?", "retry_after": extra.get("retry_after", "?")}
    if code == ErrorCode.TOO_LARGE:
        params["limit"] = human_size(settings.max_filesize)
    elif code == ErrorCode.TOO_LONG:
        params["limit"] = human_duration(settings.max_duration)
    elif code == ErrorCode.TOO_MANY_ACTIVE:
        params["limit"] = settings.max_active_jobs_per_ip
    elif code == ErrorCode.TOO_MANY_URLS:
        params["limit"] = settings.max_urls_per_request
    params.update({k: v for k, v in extra.items() if v is not None})
    return translate(code, lang, **params)


def _safe_name(text: str, fallback: str = "download") -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", text or "").strip(" ._")
    return (name or fallback)[:120]


@dataclass
class Job:
    id: str
    url: str
    platform: Platform
    options: DownloadOptions
    client_ip: str
    directory: Path
    status: JobStatus = JobStatus.QUEUED
    percent: float | None = None
    downloaded_bytes: int | None = None
    total_bytes: int | None = None
    speed: float | None = None
    eta: int | None = None
    item_index: int = 1
    item_count: int = 1
    stage: str | None = None
    title: str | None = None
    thumbnail: str | None = None
    files: list[Path] = field(default_factory=list)
    total_items: int = 1
    failed_items: int = 0
    backend: str | None = None
    error_code: ErrorCode | None = None
    error_detail: str = ""
    created_at: float = field(default_factory=time.time)
    started_at: float | None = None
    finished_at: float | None = None
    expired: bool = False
    version: int = 0
    cancel_event: threading.Event = field(default_factory=threading.Event, repr=False)
    archive_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def terminal(self) -> bool:
        return self.status in TERMINAL

    def expires_at(self, ttl_seconds: int) -> float | None:
        return self.finished_at + ttl_seconds if self.finished_at and self.status == JobStatus.DONE else None

    def to_dict(self, lang: str, settings: Settings) -> dict[str, Any]:
        error = None
        if self.error_code:
            error = {
                "code": self.error_code.value,
                "message": describe_error(self.error_code, lang, settings),
                "detail": self.error_detail,
            }
        warning = None
        if self.status == JobStatus.DONE and self.failed_items:
            warning = translate("partial", lang, failed=self.failed_items, total=self.total_items)
        return {
            "id": self.id,
            "url": self.url,
            "platform": self.platform.to_dict(),
            "status": self.status.value,
            "percent": self.percent,
            "downloaded_bytes": self.downloaded_bytes,
            "total_bytes": self.total_bytes,
            "speed": self.speed,
            "eta": self.eta,
            "item_index": self.item_index,
            "item_count": self.item_count,
            "stage": self.stage,
            "title": self.title,
            "thumbnail": self.thumbnail,
            "files": [
                {"index": i, "name": f.name, "size": f.stat().st_size if f.exists() else None}
                for i, f in enumerate(self.files)
            ],
            "backend": self.backend,
            "warning": warning,
            "error": error,
            "options": {
                "quality": self.options.quality,
                "subtitles": self.options.subtitles,
                "playlist": self.options.playlist,
            },
            "created_at": self.created_at,
            "finished_at": self.finished_at,
            "expires_at": self.expires_at(settings.file_ttl_minutes * 60),
            "expired": self.expired,
            "version": self.version,
        }


class JobManager:
    """Owns all jobs, the worker pool and the cleanup thread."""

    def __init__(self, settings: Settings, downloader: Downloader | None = None) -> None:
        self.settings = settings
        self.downloader = downloader or Downloader()
        self._jobs: dict[str, Job] = {}
        self._lock = threading.RLock()
        self._executor: ThreadPoolExecutor | None = None
        self._stop = threading.Event()
        self._cleaner: threading.Thread | None = None

    # ---- lifecycle ------------------------------------------------------ #
    def start(self) -> None:
        jobs_dir = self.settings.jobs_dir
        # Leftovers from a previous run can never be served again: wipe them.
        shutil.rmtree(jobs_dir, ignore_errors=True)
        jobs_dir.mkdir(parents=True, exist_ok=True)
        self._executor = ThreadPoolExecutor(
            max_workers=self.settings.max_concurrent_downloads, thread_name_prefix="vidgrab-dl"
        )
        self._stop.clear()
        self._cleaner = threading.Thread(target=self._cleanup_loop, name="vidgrab-cleanup", daemon=True)
        self._cleaner.start()
        log.info("Job manager started (workers=%d, dir=%s)", self.settings.max_concurrent_downloads, jobs_dir)

    def shutdown(self) -> None:
        self._stop.set()
        with self._lock:
            for job in self._jobs.values():
                job.cancel_event.set()
        if self._executor:
            self._executor.shutdown(wait=False, cancel_futures=True)
        shutil.rmtree(self.settings.jobs_dir, ignore_errors=True)

    # ---- queries -------------------------------------------------------- #
    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def active_count(self, client_ip: str | None = None) -> int:
        with self._lock:
            return sum(
                1 for j in self._jobs.values() if not j.terminal and (client_ip is None or j.client_ip == client_ip)
            )

    # ---- commands ------------------------------------------------------- #
    def submit(self, url: str, options: DownloadOptions, platform: Platform, client_ip: str) -> Job:
        if self._executor is None:
            raise RuntimeError("JobManager.start() was not called")
        s = self.settings
        with self._lock:
            if s.max_queue_size and self.active_count() >= s.max_queue_size:
                raise VidgrabError(ErrorCode.QUEUE_FULL)
            if s.max_active_jobs_per_ip and self.active_count(client_ip) >= s.max_active_jobs_per_ip:
                raise VidgrabError(ErrorCode.TOO_MANY_ACTIVE)
            if s.min_free_space:
                s.jobs_dir.mkdir(parents=True, exist_ok=True)
                if shutil.disk_usage(s.jobs_dir).free < s.min_free_space:
                    raise VidgrabError(ErrorCode.DISK_FULL)
            job_id = uuid.uuid4().hex
            job = Job(
                id=job_id,
                url=url,
                platform=platform,
                options=options,
                client_ip=client_ip,
                directory=s.jobs_dir / job_id,
            )
            self._jobs[job_id] = job
        self._executor.submit(self._run, job)
        return job

    def cancel(self, job_id: str) -> Job | None:
        job = self.get(job_id)
        if job and not job.terminal:
            job.cancel_event.set()
            if job.status == JobStatus.QUEUED:
                self._update(job, status=JobStatus.CANCELLED, error_code=ErrorCode.CANCELLED, finished_at=time.time())
        return job

    def remove(self, job_id: str) -> bool:
        job = self.get(job_id)
        if not job:
            return False
        job.cancel_event.set()
        with self._lock:
            self._jobs.pop(job_id, None)
        shutil.rmtree(job.directory, ignore_errors=True)
        return True

    def expire_files(self, job: Job) -> None:
        shutil.rmtree(job.directory, ignore_errors=True)
        self._update(job, expired=True)

    # ---- files ---------------------------------------------------------- #
    def _check_files(self, job: Job) -> None:
        if job.status != JobStatus.DONE:
            raise VidgrabError(ErrorCode.NOT_FOUND, "job is not finished")
        if job.expired or not job.directory.exists():
            raise VidgrabError(ErrorCode.EXPIRED)

    def file(self, job: Job, index: int) -> Path:
        self._check_files(job)
        if not 0 <= index < len(job.files) or not job.files[index].exists():
            raise VidgrabError(ErrorCode.NOT_FOUND, "file index out of range")
        return job.files[index]

    def primary_file(self, job: Job) -> Path:
        """The single file, or a ZIP of all files when there are several."""
        self._check_files(job)
        if len(job.files) == 1:
            return self.file(job, 0)
        return self.archive(job)

    def archive(self, job: Job) -> Path:
        self._check_files(job)
        target = job.directory / ".archive" / f"{_safe_name(job.title or 'vidgrab')}.zip"
        with job.archive_lock:
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                partial = target.with_suffix(".zip.part")
                # Media is already compressed: store without deflate to save CPU.
                with zipfile.ZipFile(partial, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
                    for path in job.files:
                        if path.exists():
                            zf.write(path, arcname=path.relative_to(job.directory).as_posix())
                partial.rename(target)
        return target

    # ---- internals ------------------------------------------------------ #
    def _update(self, job: Job, **changes: Any) -> None:
        with self._lock:
            for key, value in changes.items():
                setattr(job, key, value)
            job.version += 1

    def _on_progress(self, job: Job, update: ProgressUpdate) -> None:
        changes: dict[str, Any] = {
            "status": JobStatus(update.status),
            "item_index": update.item_index,
            "item_count": update.item_count,
            "stage": update.message,
        }
        if update.status == "downloading":
            changes.update(
                percent=update.percent,
                downloaded_bytes=update.downloaded_bytes,
                total_bytes=update.total_bytes,
                speed=update.speed,
                eta=update.eta,
            )
        elif update.status == "processing":
            changes.update(speed=None, eta=None)
        if update.title:
            changes["title"] = update.title
        if update.thumbnail and not job.thumbnail:
            changes["thumbnail"] = update.thumbnail
        self._update(job, **changes)

    def _run(self, job: Job) -> None:
        if job.cancel_event.is_set():
            if not job.terminal:
                self._update(job, status=JobStatus.CANCELLED, error_code=ErrorCode.CANCELLED, finished_at=time.time())
            return
        self._update(job, status=JobStatus.FETCHING, started_at=time.time())
        try:
            result = self.downloader.download(
                job.url,
                job.directory,
                job.options,
                on_progress=lambda update: self._on_progress(job, update),
                cancel_event=job.cancel_event,
            )
        except VidgrabError as exc:
            shutil.rmtree(job.directory, ignore_errors=True)
            status = JobStatus.CANCELLED if exc.code == ErrorCode.CANCELLED else JobStatus.ERROR
            log.info("Job %s %s: %s %s", job.id, status.value, exc.code.value, exc.detail)
            self._update(job, status=status, error_code=exc.code, error_detail=exc.detail, finished_at=time.time())
        except Exception as exc:
            log.exception("Job %s crashed", job.id)
            shutil.rmtree(job.directory, ignore_errors=True)
            self._update(
                job,
                status=JobStatus.ERROR,
                error_code=ErrorCode.UNKNOWN,
                error_detail=str(exc)[:300],
                finished_at=time.time(),
            )
        else:
            log.info("Job %s done: %d file(s) via %s", job.id, len(result.files), result.backend)
            self._update(
                job,
                status=JobStatus.DONE,
                percent=100.0,
                speed=None,
                eta=None,
                stage=None,
                files=result.files,
                title=result.title or job.title,
                thumbnail=job.thumbnail or result.thumbnail,
                total_items=result.total_items,
                failed_items=result.failed_items,
                backend=result.backend,
                finished_at=time.time(),
            )

    def cleanup_once(self, now: float | None = None) -> int:
        """Delete expired files and forget old jobs. Returns how many jobs were forgotten."""
        now = now or time.time()
        ttl = self.settings.file_ttl_minutes * 60
        forgotten = 0
        with self._lock:
            jobs = list(self._jobs.values())
        for job in jobs:
            if not job.terminal or not job.finished_at:
                continue
            age = now - job.finished_at
            if age > ttl and not job.expired:
                self.expire_files(job)
            if age > ttl + 3600:  # keep the metadata one more hour so the UI can say "expired"
                with self._lock:
                    self._jobs.pop(job.id, None)
                forgotten += 1
        return forgotten

    def _cleanup_loop(self) -> None:
        while not self._stop.wait(30):
            try:
                self.cleanup_once()
            except Exception:
                log.exception("Cleanup failed")
