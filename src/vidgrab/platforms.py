"""Platform detection.

Detection is offline (no network request): first a curated table of popular
platforms (nice names, brand colors, adult flag), then yt-dlp's ~1800
extractors, then gallery-dl's extractors. Anything else falls back to yt-dlp's
generic extractor, which handles many pages with embedded video.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from functools import lru_cache
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Platform:
    key: str
    name: str
    color: str = "#64748b"
    adult: bool = False
    backend: str = "yt-dlp"  # "yt-dlp", "gallery-dl" or "generic"

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


# (key, display name, brand color, domains, adult)
_KNOWN: list[tuple[str, str, str, tuple[str, ...], bool]] = [
    ("youtube", "YouTube", "#ff0000", ("youtube.com", "youtu.be", "youtube-nocookie.com"), False),
    ("facebook", "Facebook", "#1877f2", ("facebook.com", "fb.watch", "fb.com"), False),
    ("instagram", "Instagram", "#e1306c", ("instagram.com", "instagr.am"), False),
    ("twitter", "X / Twitter", "#111111", ("twitter.com", "x.com", "t.co"), False),
    ("tiktok", "TikTok", "#25f4ee", ("tiktok.com",), False),
    ("reddit", "Reddit", "#ff4500", ("reddit.com", "redd.it"), False),
    ("twitch", "Twitch", "#9146ff", ("twitch.tv",), False),
    ("vimeo", "Vimeo", "#1ab7ea", ("vimeo.com",), False),
    ("dailymotion", "Dailymotion", "#0066dc", ("dailymotion.com", "dai.ly"), False),
    ("soundcloud", "SoundCloud", "#ff5500", ("soundcloud.com",), False),
    ("bilibili", "Bilibili", "#00a1d6", ("bilibili.com", "b23.tv"), False),
    ("kwai", "Kwai", "#ff7a00", ("kwai.com",), False),
    ("pinterest", "Pinterest", "#e60023", ("pinterest.com", "pin.it"), False),
    ("linkedin", "LinkedIn", "#0a66c2", ("linkedin.com",), False),
    ("bluesky", "Bluesky", "#1185fe", ("bsky.app",), False),
    ("threads", "Threads", "#000000", ("threads.net", "threads.com"), False),
    ("tumblr", "Tumblr", "#36465d", ("tumblr.com",), False),
    ("rumble", "Rumble", "#85c742", ("rumble.com",), False),
    ("kick", "Kick", "#53fc18", ("kick.com",), False),
    ("streamable", "Streamable", "#0f90fa", ("streamable.com",), False),
    ("globoplay", "Globoplay", "#fb0234", ("globoplay.globo.com", "g1.globo.com"), False),
    # Adult platforms (require 18+ confirmation)
    ("pornhub", "Pornhub", "#ff9000", ("pornhub.com", "pornhub.org", "pornhub.net", "pornhubpremium.com"), True),
    ("xvideos", "XVideos", "#de2600", ("xvideos.com", "xvideos.es", "xvideos2.com", "xvideos3.com"), True),
    ("xnxx", "XNXX", "#3d6fb6", ("xnxx.com", "xnxx.tv", "xnxx.health"), True),
    (
        "xhamster",
        "xHamster",
        "#f2393b",
        ("xhamster.com", "xhamster.desi", "xhamster2.com", "xhamster3.com", "xhamster19.com"),
        True,
    ),
    ("redtube", "RedTube", "#a1000e", ("redtube.com", "redtube.com.br"), True),
    ("youporn", "YouPorn", "#ec567c", ("youporn.com",), True),
    ("spankbang", "SpankBang", "#d1283e", ("spankbang.com",), True),
    ("eporner", "Eporner", "#2e8bdb", ("eporner.com",), True),
    ("tube8", "Tube8", "#e1462c", ("tube8.com",), True),
    ("beeg", "Beeg", "#ff3366", ("beeg.com",), True),
    ("motherless", "Motherless", "#555555", ("motherless.com",), True),
    ("tnaflix", "TNAFlix", "#e0292f", ("tnaflix.com", "empflix.com"), True),
    ("youjizz", "YouJizz", "#ec1c24", ("youjizz.com",), True),
    ("drtuber", "DrTuber", "#ff6600", ("drtuber.com",), True),
    ("txxx", "Txxx", "#f6b72a", ("txxx.com",), True),
    ("thisvid", "ThisVid", "#777777", ("thisvid.com",), True),
    ("4tube", "4tube", "#c8102e", ("4tube.com",), True),
    ("porntrex", "PornTrex", "#ff3355", ("porntrex.com",), True),
    ("hqporner", "HQporner", "#b0001a", ("hqporner.com",), True),
    ("onlyfans", "OnlyFans", "#00aff0", ("onlyfans.com",), True),
    ("fansly", "Fansly", "#1fa7f8", ("fansly.com",), True),
    ("rule34video", "Rule34Video", "#2b9348", ("rule34video.com",), True),
]

_DOMAIN_INDEX: dict[str, Platform] = {}
for _key, _name, _color, _domains, _adult in _KNOWN:
    _platform = Platform(_key, _name, _color, _adult)
    for _domain in _domains:
        _DOMAIN_INDEX[_domain] = _platform

GENERIC = Platform("generic", "Generic", "#64748b", False, "generic")

# Extra substrings that strongly suggest an adult site we don't list explicitly.
# (Extraction also checks yt-dlp's ``age_limit`` metadata, so this list can stay conservative.)
_ADULT_HINTS = ("porn", "xxx", "hentai", "xvideo", "xnxx", "nsfw")


def hostname(url: str) -> str:
    """Return the lowercase hostname of ``url`` without a leading ``www.``/``m.``."""
    try:
        host = (urlsplit(url.strip()).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""
    for prefix in ("www.", "m.", "mobile.", "web."):
        if host.startswith(prefix):
            host = host[len(prefix) :]
    return host


def _match_known(host: str) -> Platform | None:
    parts = host.split(".")
    # Try "a.b.c.com", "b.c.com", "c.com" — longest suffix first.
    for i in range(len(parts) - 1):
        candidate = ".".join(parts[i:])
        if candidate in _DOMAIN_INDEX:
            return _DOMAIN_INDEX[candidate]
    return None


@lru_cache(maxsize=1)
def _ytdlp_extractors() -> list[type]:
    from yt_dlp.extractor import gen_extractor_classes

    return [ie for ie in gen_extractor_classes() if ie.ie_key() != "Generic"]


def _match_ytdlp(url: str) -> Platform | None:
    for ie in _ytdlp_extractors():
        try:
            if ie.suitable(url):
                name = getattr(ie, "IE_NAME", None) or ie.ie_key()
                name = str(name).split(":")[0]
                return Platform(ie.ie_key().lower(), name, "#64748b", False, "yt-dlp")
        except Exception:  # noqa: BLE001, S112 - a buggy extractor regex must not break detection
            continue
    return None


def _match_gallerydl(url: str) -> Platform | None:
    try:
        from gallery_dl import extractor
    except ImportError:
        return None
    try:
        found = extractor.find(url)
    except Exception:  # noqa: BLE001
        return None
    if not found:
        return None
    category = getattr(found, "category", "") or type(found).__name__
    return Platform(f"gdl-{category}", str(category).capitalize(), "#64748b", False, "gallery-dl")


def is_adult_host(host: str) -> bool:
    known = _match_known(host)
    if known:
        return known.adult
    return any(hint in host for hint in _ADULT_HINTS)


@lru_cache(maxsize=2048)
def detect(url: str) -> Platform:
    """Detect which platform a URL belongs to (offline, cached)."""
    host = hostname(url)
    if not host:
        return GENERIC
    known = _match_known(host)
    if known:
        return known
    platform = _match_ytdlp(url) or _match_gallerydl(url)
    if platform is None:
        platform = GENERIC
    if is_adult_host(host):
        return Platform(platform.key, platform.name, platform.color, True, platform.backend)
    return platform
