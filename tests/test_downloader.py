"""Download engine tests. End-to-end tests use a local HTTP server (no internet)."""

from __future__ import annotations

import subprocess
import threading
from pathlib import Path

import pytest

from vidgrab import downloader as dl
from vidgrab.downloader import Downloader, DownloadOptions, ProgressUpdate, build_ydl_opts, format_selector
from vidgrab.errors import ErrorCode, VidgrabError

from .conftest import requires_ffmpeg


def test_format_selector() -> None:
    assert format_selector("best") == "bv*+ba/b"
    assert "height<=720" in format_selector("720")
    assert format_selector("audio_mp3") == "ba/b"
    assert format_selector("audio_m4a").startswith("ba[ext=m4a]")


def test_options_validation() -> None:
    with pytest.raises(ValueError):
        DownloadOptions(quality="4k")
    with pytest.raises(ValueError):
        DownloadOptions(subtitles="burned")


def test_build_opts_video(tmp_path: Path) -> None:
    opts = build_ydl_opts(DownloadOptions(quality="1080", subtitles="embed", max_filesize=10), tmp_path)
    assert opts["merge_output_format"] == "mp4"
    assert opts["noplaylist"] is True
    assert opts["max_filesize"] == 10
    keys = [pp["key"] for pp in opts["postprocessors"]]
    assert "FFmpegEmbedSubtitle" in keys and "FFmpegExtractAudio" not in keys
    assert opts["writesubtitles"] is True


def test_build_opts_audio_playlist(tmp_path: Path) -> None:
    opts = build_ydl_opts(
        DownloadOptions(quality="audio_mp3", subtitles="embed", playlist=True, max_playlist_items=5), tmp_path
    )
    keys = [pp["key"] for pp in opts["postprocessors"]]
    assert "FFmpegExtractAudio" in keys and "FFmpegEmbedSubtitle" not in keys  # audio: subs go to .srt
    assert "FFmpegSubtitlesConvertor" in keys
    assert opts["playlistend"] == 5 and opts["noplaylist"] is False
    assert opts["ignoreerrors"] == "only_download"
    assert "playlist_autonumber" in opts["outtmpl"]["default"]


def test_gallerydl_fallback_is_used(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[str] = []

    def fail(*_args: object, **_kw: object) -> None:
        raise VidgrabError(ErrorCode.NO_MEDIA, "There is no video in this post")

    def gallery(self: Downloader, url: str, *_args: object) -> dl.DownloadResult:
        calls.append(url)
        return dl.DownloadResult(files=[tmp_path / "a.jpg"], backend="gallery-dl")

    monkeypatch.setattr(Downloader, "_download_ytdlp", fail)
    monkeypatch.setattr(Downloader, "_download_gallerydl", gallery)
    monkeypatch.setattr(dl, "gallerydl_supports", lambda _url: True)
    result = Downloader().download("https://www.instagram.com/p/abc/", tmp_path, DownloadOptions())
    assert result.backend == "gallery-dl" and calls

    # ...but never for other errors
    monkeypatch.setattr(
        Downloader, "_download_ytdlp", lambda *a, **k: (_ for _ in ()).throw(VidgrabError(ErrorCode.PRIVATE))
    )
    with pytest.raises(VidgrabError) as info:
        Downloader().download("https://www.instagram.com/p/abc/", tmp_path, DownloadOptions())
    assert info.value.code == ErrorCode.PRIVATE


# ---- end to end (local server) -----------------------------------------------
@requires_ffmpeg
@pytest.mark.parametrize(
    ("quality", "ext"), [("best", ".mp4"), ("480", ".mp4"), ("audio_mp3", ".mp3"), ("audio_m4a", ".m4a")]
)
def test_download_qualities(media_server: str, out_dir: Path, quality: str, ext: str) -> None:
    updates: list[ProgressUpdate] = []
    result = Downloader().download(
        f"{media_server}/page.html", out_dir, DownloadOptions(quality=quality), updates.append
    )
    assert len(result.files) == 1
    assert result.files[0].suffix == ext
    assert result.files[0].stat().st_size > 1000
    assert result.title and "teste" in result.title
    assert updates[0].status == "fetching"
    assert any(u.status == "downloading" for u in updates)
    assert not list(out_dir.glob("*.part"))


@requires_ffmpeg
def test_download_embedded_subtitles(media_server: str, out_dir: Path) -> None:
    result = Downloader().download(f"{media_server}/subs.html", out_dir, DownloadOptions(subtitles="embed"))
    assert len(result.files) == 1
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(result.files[0])],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "subtitle" in probe.stdout


@requires_ffmpeg
def test_download_subtitle_file(media_server: str, out_dir: Path) -> None:
    result = Downloader().download(f"{media_server}/subs.html", out_dir, DownloadOptions(subtitles="file"))
    suffixes = sorted(f.suffix for f in result.files)
    assert suffixes == [".mp4", ".srt"]


@requires_ffmpeg
def test_download_too_large(media_server: str, out_dir: Path) -> None:
    with pytest.raises(VidgrabError) as info:
        Downloader().download(f"{media_server}/page.html", out_dir, DownloadOptions(max_filesize=1000))
    assert info.value.code == ErrorCode.TOO_LARGE


@requires_ffmpeg
def test_download_not_found(media_server: str, out_dir: Path) -> None:
    with pytest.raises(VidgrabError) as info:
        Downloader().download(f"{media_server}/missing.html", out_dir, DownloadOptions())
    assert info.value.code == ErrorCode.UNAVAILABLE


@requires_ffmpeg
def test_download_cancel(media_server: str, out_dir: Path) -> None:
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(VidgrabError) as info:
        Downloader().download(f"{media_server}/page.html", out_dir, DownloadOptions(), cancel_event=cancel)
    assert info.value.code == ErrorCode.CANCELLED


@requires_ffmpeg
def test_probe(media_server: str) -> None:
    info = Downloader().probe(f"{media_server}/page.html")
    assert "teste" in info.title
    assert info.is_playlist is False
