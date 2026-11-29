"""Fast unit tests: no network, no ffmpeg."""

from __future__ import annotations

import pytest

from vidgrab.config import Settings, parse_rate, parse_size
from vidgrab.errors import ErrorCode, VidgrabError, classify
from vidgrab.i18n import human_duration, human_size, normalize_lang, translate
from vidgrab.netguard import validate_url
from vidgrab.platforms import detect, hostname
from vidgrab.ratelimit import RateLimiter


# ---- config ------------------------------------------------------------------
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0", 0),
        ("", 0),
        ("500", 500),
        ("1K", 1024),
        ("2G", 2 * 1024**3),
        ("1.5m", int(1.5 * 1024**2)),
        ("10MB", 10 * 1024**2),
    ],
)
def test_parse_size(raw: str, expected: int) -> None:
    assert parse_size(raw) == expected


def test_parse_size_invalid() -> None:
    with pytest.raises(ValueError):
        parse_size("lots")


def test_parse_rate() -> None:
    assert parse_rate("10/minute") == (10, 60)
    assert parse_rate("100 / hour") == (100, 3600)
    assert parse_rate("5/s") == (5, 1)
    with pytest.raises(ValueError):
        parse_rate("ten per minute")


def test_settings_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIDGRAB_MAX_FILESIZE", "1G")
    monkeypatch.setenv("VIDGRAB_ALLOW_ADULT", "false")
    monkeypatch.setenv("VIDGRAB_RATE_LIMIT_JOBS", "3/minute")
    monkeypatch.setenv("VIDGRAB_SUBTITLE_LANGS", "pt-BR, en")
    s = Settings.from_env()
    assert s.max_filesize == 1024**3
    assert s.allow_adult is False
    assert s.rate_limit_jobs == (3, 60)
    assert s.subtitle_langs == ["pt-BR", "en"]


# ---- errors ------------------------------------------------------------------
@pytest.mark.parametrize(
    ("message", "code"),
    [
        ("ERROR: [youtube] abc: Private video. Sign in if you've been granted access", ErrorCode.PRIVATE),
        ("ERROR: [youtube] abc: Video unavailable. This video has been removed by the uploader", ErrorCode.UNAVAILABLE),
        ("The uploader has not made this video available in your country", ErrorCode.GEO_BLOCKED),
        (
            "ERROR: [youtube] x: Sign in to confirm your age. This video may be inappropriate for some users.",
            ErrorCode.AGE_RESTRICTED,
        ),
        ("ERROR: [youtube] x: Sign in to confirm you're not a bot.", ErrorCode.BOT_CHECK),
        (
            "ERROR: [instagram] x: Requested content is not available, rate-limit reached or login required. Use --cookies",
            ErrorCode.LOGIN_REQUIRED,
        ),
        ("ERROR: Unsupported URL: https://example.com/", ErrorCode.UNSUPPORTED),
        ("ERROR: [instagram] x: There is no video in this post", ErrorCode.NO_MEDIA),
        ("ERROR: Requested format is not available. Use --list-formats", ErrorCode.FORMAT_UNAVAILABLE),
        ("ERROR: [generic] x: Unable to download webpage: HTTP Error 404: Not Found", ErrorCode.UNAVAILABLE),
        ("HTTP Error 429: Too Many Requests", ErrorCode.UPSTREAM_RATE_LIMITED),
        ("This live event will begin in 3 hours.", ErrorCode.LIVE),
        ("ERROR: This video is DRM protected", ErrorCode.DRM),
        ("ERROR: Postprocessing: ffprobe and ffmpeg not found. Please install", ErrorCode.FFMPEG_MISSING),
        ("<urlopen error timed out>", ErrorCode.NETWORK),
        ("something nobody expected", ErrorCode.UNKNOWN),
    ],
)
def test_classify(message: str, code: ErrorCode) -> None:
    assert classify(message) == code


def test_classify_passthrough() -> None:
    assert classify(VidgrabError(ErrorCode.TOO_LONG)) == ErrorCode.TOO_LONG


# ---- i18n --------------------------------------------------------------------
def test_every_error_code_is_translated() -> None:
    for code in ErrorCode:
        for lang in ("pt", "en"):
            text = translate(code, lang, limit="1 GB", retry_after=5)
            assert text and text != str(code) and "{" not in text


def test_translate_without_params_does_not_crash() -> None:
    assert "{" not in translate(ErrorCode.TOO_LARGE, "pt")


def test_normalize_lang() -> None:
    assert normalize_lang("pt-BR,pt;q=0.9,en;q=0.8") == "pt"
    assert normalize_lang("en-US") == "en"
    assert normalize_lang("de-DE,en;q=0.5") == "en"
    assert normalize_lang("fr", default="en") == "en"
    assert normalize_lang(None) == "pt"


def test_human_helpers() -> None:
    assert human_size(1536) == "1.5 KB"
    assert human_size(None) == "?"
    assert human_duration(3725) == "1:02:05"
    assert human_duration(65) == "1:05"


# ---- platforms ---------------------------------------------------------------
@pytest.mark.parametrize(
    ("url", "key", "adult"),
    [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "youtube", False),
        ("https://youtu.be/dQw4w9WgXcQ", "youtube", False),
        ("https://m.youtube.com/shorts/abc", "youtube", False),
        ("https://x.com/user/status/123", "twitter", False),
        ("https://www.instagram.com/reel/abc/", "instagram", False),
        ("https://vm.tiktok.com/ZMabc/", "tiktok", False),
        ("https://old.reddit.com/r/videos/comments/abc/x/", "reddit", False),
        ("https://www.pornhub.com/view_video.php?viewkey=abc", "pornhub", True),
        ("https://www.xvideos.com/video123/x", "xvideos", True),
        ("https://www.xnxx.com/video-abc/x", "xnxx", True),
    ],
)
def test_detect_known(url: str, key: str, adult: bool) -> None:
    platform = detect(url)
    assert platform.key == key
    assert platform.adult is adult


def test_detect_via_ytdlp_extractor() -> None:
    platform = detect("https://www.ted.com/talks/some_talk_name")
    assert platform.backend == "yt-dlp"
    assert platform.key != "generic"


def test_detect_generic_and_adult_hint() -> None:
    assert detect("https://example.com/video.html").key == "generic"
    assert detect("https://some-unknown-porn-site.example/v/1").adult is True


def test_hostname() -> None:
    assert hostname("https://WWW.YouTube.com/watch") == "youtube.com"
    assert hostname("not a url") == ""


# ---- netguard ----------------------------------------------------------------
def test_validate_url_adds_scheme() -> None:
    assert validate_url("youtu.be/abc", block_private=False) == "https://youtu.be/abc"


@pytest.mark.parametrize(
    "url",
    [
        "",
        "ftp://example.com/x",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "https://user:pw@example.com/",
        "https://exa mple.com",
        "http://localhost:99999/",
        "https://nodot/",
    ],
)
def test_validate_url_rejects(url: str) -> None:
    with pytest.raises(VidgrabError) as info:
        validate_url(url, block_private=False)
    assert info.value.code == ErrorCode.INVALID_URL


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8000/",
        "http://10.0.0.5/x",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://192.168.1.1/",
        "http://localhost/",
        "http://[::ffff:127.0.0.1]/",
    ],
)
def test_block_private(url: str) -> None:
    with pytest.raises(VidgrabError) as info:
        validate_url(url, block_private=True)
    assert info.value.code == ErrorCode.BLOCKED_URL


def test_public_ip_literal_allowed() -> None:
    assert validate_url("http://8.8.8.8/video", block_private=True) == "http://8.8.8.8/video"


# ---- rate limiter ------------------------------------------------------------
def test_rate_limiter_window() -> None:
    limiter = RateLimiter(3, 60)
    assert [limiter.hit("a", now=0)[0] for _ in range(3)] == [True, True, True]
    allowed, retry = limiter.hit("a", now=10)
    assert not allowed and retry == 50
    assert limiter.hit("b", now=10)[0] is True  # independent keys
    assert limiter.hit("a", now=61)[0] is True  # window slid


def test_rate_limiter_cost_and_disabled() -> None:
    limiter = RateLimiter(5, 60)
    assert limiter.hit("a", cost=4, now=0)[0]
    assert not limiter.hit("a", cost=2, now=1)[0]
    assert RateLimiter(0, 60).hit("x", cost=1000)[0]
