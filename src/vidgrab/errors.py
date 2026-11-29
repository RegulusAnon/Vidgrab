"""Error codes and classification of yt-dlp / gallery-dl failures.

yt-dlp reports most problems as free-form text. :func:`classify` turns that
text into a stable :class:`ErrorCode` so the UI can show a clear, translated
message ("this video is private", "geo-blocked", ...) instead of a stack trace.
"""

from __future__ import annotations

import re
from enum import Enum


class ErrorCode(str, Enum):
    INVALID_URL = "invalid_url"
    BLOCKED_URL = "blocked_url"
    UNSUPPORTED = "unsupported"
    PRIVATE = "private"
    GEO_BLOCKED = "geo_blocked"
    LOGIN_REQUIRED = "login_required"
    AGE_RESTRICTED = "age_restricted"
    BOT_CHECK = "bot_check"
    UNAVAILABLE = "unavailable"
    COPYRIGHT = "copyright"
    DRM = "drm"
    LIVE = "live"
    NO_MEDIA = "no_media"
    FORMAT_UNAVAILABLE = "format_unavailable"
    TOO_LARGE = "too_large"
    TOO_LONG = "too_long"
    UPSTREAM_RATE_LIMITED = "upstream_rate_limited"
    NETWORK = "network"
    FFMPEG_MISSING = "ffmpeg_missing"
    ADULT_CONFIRMATION_REQUIRED = "adult_confirmation_required"
    ADULT_DISABLED = "adult_disabled"
    PLAYLISTS_DISABLED = "playlists_disabled"
    RATE_LIMITED = "rate_limited"
    QUEUE_FULL = "queue_full"
    TOO_MANY_ACTIVE = "too_many_active"
    DISK_FULL = "disk_full"
    TOO_MANY_URLS = "too_many_urls"
    UNAUTHORIZED = "unauthorized"
    NOT_FOUND = "not_found"
    EXPIRED = "expired"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


class VidgrabError(Exception):
    """An error with a stable machine-readable code and an optional technical detail."""

    def __init__(self, code: ErrorCode, detail: str = "") -> None:
        super().__init__(f"{code.value}: {detail}" if detail else code.value)
        self.code = code
        self.detail = detail


# Order matters: the first matching rule wins, so specific rules come first.
_RULES: list[tuple[ErrorCode, tuple[str, ...]]] = [
    (ErrorCode.FFMPEG_MISSING, (r"ffmpeg (is )?not (installed|found)", r"ffprobe and ffmpeg not found")),
    (ErrorCode.TOO_LARGE, (r"larger than max-filesize", r"filesize.*exceeds")),
    (ErrorCode.DRM, (r"\bdrm\b", r"drm[- ]protected")),
    (ErrorCode.BOT_CHECK, (r"confirm you.?re not a bot", r"captcha")),
    (
        ErrorCode.AGE_RESTRICTED,
        (r"confirm your age", r"age[- ]restricted", r"inappropriate for some users", r"age verification"),
    ),
    (
        ErrorCode.PRIVATE,
        (r"private video", r"video is private", r"this (post|account|content|profile) is private", r"\bis private\b"),
    ),
    (
        ErrorCode.GEO_BLOCKED,
        (
            r"geo[- ]?restrict",
            r"available (in|from) your (country|location|region)",
            r"blocked in your country",
            r"geo[- ]?block",
        ),
    ),
    (ErrorCode.COPYRIGHT, (r"copyright", r"blocked it on copyright", r"dmca")),
    (
        ErrorCode.LOGIN_REQUIRED,
        (
            r"login required",
            r"requires? (a )?log ?in",
            r"log ?in to (view|watch|access)",
            r"sign in to",
            r"use --cookies",
            r"--cookies-from-browser",
            r"account authentication",
            r"only available (to|for) (registered|subscribers|members)",
            r"members[- ]only",
            r"subscriber[- ]only",
        ),
    ),
    (
        ErrorCode.LIVE,
        (r"live event will begin", r"premieres? in", r"this live event", r"is a live stream", r"\bis_upcoming\b"),
    ),
    (ErrorCode.UPSTREAM_RATE_LIMITED, (r"http error 429", r"too many requests", r"rate[- ]limit")),
    (ErrorCode.UNSUPPORTED, (r"unsupported url", r"no suitable extractor", r"no extractor found")),
    (ErrorCode.INVALID_URL, (r"is not a valid url", r"invalid url")),
    (ErrorCode.FORMAT_UNAVAILABLE, (r"requested format is not available", r"format.*not available")),
    (
        ErrorCode.NO_MEDIA,
        (
            r"no video formats found",
            r"there is no video",
            r"there's no video",
            r"no media found",
            r"no video (in|on) this",
            r"does not contain (a )?video",
        ),
    ),
    (
        ErrorCode.UNAVAILABLE,
        (
            r"video unavailable",
            r"has been removed",
            r"been deleted",
            r"no longer available",
            r"does not exist",
            r"http error 404",
            r"\b404\b",
            r"not found",
            r"is unavailable",
            r"content isn.?t available",
            r"terminated",
        ),
    ),
    (
        ErrorCode.NETWORK,
        (
            r"timed? ?out",
            r"connection (refused|reset|aborted|error)",
            r"network is unreachable",
            r"name or service not known",
            r"temporary failure in name resolution",
            r"failed to resolve",
            r"getaddrinfo failed",
            r"\bssl\b",
            r"unable to download webpage",
            r"remote end closed",
            r"incompleteread",
        ),
    ),
]

_COMPILED = [(code, re.compile("|".join(patterns), re.IGNORECASE)) for code, patterns in _RULES]
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def clean_message(message: str) -> str:
    """Strip ANSI colors and the noisy ``ERROR: [extractor] id:`` prefix from yt-dlp messages."""
    text = _ANSI.sub("", str(message)).strip()
    text = re.sub(r"^(ERROR|WARNING):\s*", "", text)
    # yt-dlp appends a long "please report this issue..." footer to unexpected errors.
    text = re.split(r";?\s*please report this issue on", text, maxsplit=1, flags=re.IGNORECASE)[0].strip()
    return text[:500]


def classify(error: BaseException | str) -> ErrorCode:
    """Map an exception or message to the most specific :class:`ErrorCode`."""
    if isinstance(error, VidgrabError):
        return error.code
    text = clean_message(str(error))
    for code, pattern in _COMPILED:
        if pattern.search(text):
            return code
    return ErrorCode.UNKNOWN
