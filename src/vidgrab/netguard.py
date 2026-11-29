"""URL validation and basic SSRF protection for public deployments.

When ``block_private_networks`` is enabled, URLs whose host resolves to a
loopback, private, link-local or otherwise reserved address are rejected, so
the server can't be used to probe its own internal network (e.g. cloud
metadata endpoints such as 169.254.169.254).

Limitation: this checks the initial URL only. Redirects followed later by
yt-dlp are not re-validated; run the container in an isolated network if you
need stronger guarantees.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit, urlunsplit

from vidgrab.errors import ErrorCode, VidgrabError

MAX_URL_LENGTH = 2048


def normalize_url(raw: str) -> str:
    """Trim, add a missing scheme and validate the basic shape of a URL."""
    url = (raw or "").strip().strip("<>\"'")
    if not url or len(url) > MAX_URL_LENGTH or any(c.isspace() for c in url):
        raise VidgrabError(ErrorCode.INVALID_URL, "empty, too long or contains spaces")
    if "://" not in url:
        url = "https://" + url
    try:
        parts = urlsplit(url)
        host = parts.hostname
        _ = parts.port  # raises ValueError on a bad port
    except ValueError as exc:
        raise VidgrabError(ErrorCode.INVALID_URL, str(exc)) from exc
    if parts.scheme.lower() not in {"http", "https"}:
        raise VidgrabError(ErrorCode.INVALID_URL, f"scheme {parts.scheme!r} not allowed")
    if not host or ("." not in host and host != "localhost" and ":" not in host):
        raise VidgrabError(ErrorCode.INVALID_URL, "missing or incomplete host")
    if parts.username or parts.password:
        raise VidgrabError(ErrorCode.INVALID_URL, "credentials in URL are not allowed")
    return urlunsplit((parts.scheme.lower(), parts.netloc, parts.path, parts.query, parts.fragment))


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def ensure_public_host(url: str) -> None:
    """Raise :class:`VidgrabError` if the URL's host resolves to a non-public address."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError) as exc:
        raise VidgrabError(ErrorCode.INVALID_URL, f"could not resolve host {host!r}") from exc
    if not infos:
        raise VidgrabError(ErrorCode.INVALID_URL, f"could not resolve host {host!r}")
    for info in infos:
        if not _is_public(str(info[4][0])):
            raise VidgrabError(ErrorCode.BLOCKED_URL, f"{host} resolves to a non-public address")


def validate_url(raw: str, *, block_private: bool) -> str:
    """Normalize ``raw`` and, optionally, enforce that it points to the public internet."""
    url = normalize_url(raw)
    if block_private:
        ensure_public_host(url)
    return url
