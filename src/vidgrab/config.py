"""Runtime configuration, read from environment variables (prefix ``VIDGRAB_``).

Every setting has a safe default so the app runs with zero configuration.
See ``.env.example`` for the full, documented list.
"""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

_SIZE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([kmgt]?)i?b?\s*$", re.IGNORECASE)
_RATE_RE = re.compile(r"^\s*(\d+)\s*/\s*(second|minute|hour|day|s|m|h|d)\s*$", re.IGNORECASE)
_UNITS = {"": 1, "k": 1024, "m": 1024**2, "g": 1024**3, "t": 1024**4}
_PERIODS = {"s": 1, "second": 1, "m": 60, "minute": 60, "h": 3600, "hour": 3600, "d": 86400, "day": 86400}


def parse_size(value: str | int | None) -> int:
    """Parse a human size such as ``"2G"``, ``"500MB"`` or ``"0"`` into bytes (0 = unlimited)."""
    if value is None or value == "":
        return 0
    if isinstance(value, int):
        return value
    match = _SIZE_RE.match(str(value))
    if not match:
        raise ValueError(f"Invalid size: {value!r} (examples: 500M, 2G, 0)")
    number, unit = match.groups()
    return int(float(number) * _UNITS[unit.lower()])


def parse_rate(value: str) -> tuple[int, int]:
    """Parse ``"10/minute"`` into ``(10, 60)``. ``"0/minute"`` disables the limit."""
    match = _RATE_RE.match(value)
    if not match:
        raise ValueError(f"Invalid rate: {value!r} (examples: 10/minute, 100/hour)")
    count, period = match.groups()
    return int(count), _PERIODS[period.lower()]


def _env(name: str, default: str) -> str:
    return os.environ.get(f"VIDGRAB_{name}", default).strip()


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(f"VIDGRAB_{name}")
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on", "sim"}


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(f"VIDGRAB_{name}")
    return int(raw) if raw and raw.strip() else default


def _env_list(name: str, default: str) -> list[str]:
    return [item.strip() for item in _env(name, default).split(",") if item.strip()]


@dataclass
class Settings:
    # Storage -----------------------------------------------------------------
    data_dir: Path = field(default_factory=lambda: Path(tempfile.gettempdir()) / "vidgrab")
    file_ttl_minutes: int = 30
    delete_after_download: bool = False
    min_free_space: int = parse_size("1G")

    # Capacity / abuse protection ---------------------------------------------
    max_concurrent_downloads: int = 3
    max_queue_size: int = 50
    max_active_jobs_per_ip: int = 3
    max_urls_per_request: int = 10
    rate_limit_jobs: tuple[int, int] = (10, 60)
    rate_limit_info: tuple[int, int] = (30, 60)
    trust_proxy_headers: bool = False
    access_token: str = ""
    block_private_networks: bool = True

    # Download limits ---------------------------------------------------------
    max_filesize: int = parse_size("4G")
    max_duration: int = 4 * 3600
    max_playlist_items: int = 25
    allow_playlists: bool = True
    allow_adult: bool = True
    allow_live: bool = False

    # Backends ----------------------------------------------------------------
    enable_gallery_dl: bool = True
    subtitle_langs: list[str] = field(default_factory=lambda: ["pt.*", "en.*"])
    cookies_file: str = ""
    proxy: str = ""
    socket_timeout: int = 30

    # Web ---------------------------------------------------------------------
    default_lang: str = "pt"
    cors_origins: list[str] = field(default_factory=list)
    log_level: str = "INFO"

    @classmethod
    def from_env(cls) -> Settings:
        """Build settings from ``VIDGRAB_*`` environment variables."""
        default_dir = str(Path(tempfile.gettempdir()) / "vidgrab")
        return cls(
            data_dir=Path(_env("DATA_DIR", default_dir)).expanduser(),
            file_ttl_minutes=_env_int("FILE_TTL_MINUTES", 30),
            delete_after_download=_env_bool("DELETE_AFTER_DOWNLOAD", False),
            min_free_space=parse_size(_env("MIN_FREE_SPACE", "1G")),
            max_concurrent_downloads=max(1, _env_int("MAX_CONCURRENT_DOWNLOADS", 3)),
            max_queue_size=_env_int("MAX_QUEUE_SIZE", 50),
            max_active_jobs_per_ip=_env_int("MAX_ACTIVE_JOBS_PER_IP", 3),
            max_urls_per_request=max(1, _env_int("MAX_URLS_PER_REQUEST", 10)),
            rate_limit_jobs=parse_rate(_env("RATE_LIMIT_JOBS", "10/minute")),
            rate_limit_info=parse_rate(_env("RATE_LIMIT_INFO", "30/minute")),
            trust_proxy_headers=_env_bool("TRUST_PROXY_HEADERS", False),
            access_token=_env("ACCESS_TOKEN", ""),
            block_private_networks=_env_bool("BLOCK_PRIVATE_NETWORKS", True),
            max_filesize=parse_size(_env("MAX_FILESIZE", "4G")),
            max_duration=_env_int("MAX_DURATION", 4 * 3600),
            max_playlist_items=_env_int("MAX_PLAYLIST_ITEMS", 25),
            allow_playlists=_env_bool("ALLOW_PLAYLISTS", True),
            allow_adult=_env_bool("ALLOW_ADULT", True),
            allow_live=_env_bool("ALLOW_LIVE", False),
            enable_gallery_dl=_env_bool("ENABLE_GALLERY_DL", True),
            subtitle_langs=_env_list("SUBTITLE_LANGS", "pt.*,en.*"),
            cookies_file=_env("COOKIES_FILE", ""),
            proxy=_env("PROXY", ""),
            socket_timeout=_env_int("SOCKET_TIMEOUT", 30),
            default_lang=_env("DEFAULT_LANG", "pt").lower()[:2],
            cors_origins=_env_list("CORS_ORIGINS", ""),
            log_level=_env("LOG_LEVEL", "INFO").upper(),
        )

    @property
    def jobs_dir(self) -> Path:
        return self.data_dir / "jobs"
