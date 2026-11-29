from __future__ import annotations

import functools
import shutil
import subprocess
import threading
from collections.abc import Iterator
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
requires_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg not installed")


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:  # keep test output clean
        pass


@pytest.fixture(scope="session")
def media_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """A local HTTP server with a tiny MP4, a subtitle and HTML pages embedding them."""
    if not HAS_FFMPEG:
        pytest.skip("ffmpeg not installed")
    root = tmp_path_factory.mktemp("media")
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=3:size=640x360:rate=25",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=3",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(root / "sample.mp4"),
        ],
        check=True,
    )
    (root / "sub.pt.vtt").write_text("WEBVTT\n\n00:00:00.000 --> 00:00:03.000\nOlá mundo\n", encoding="utf-8")
    (root / "page.html").write_text(
        '<html><head><meta property="og:title" content="Vídeo de teste"></head>'
        '<body><video src="sample.mp4" controls></video></body></html>',
        encoding="utf-8",
    )
    (root / "subs.html").write_text(
        "<html><head><title>Com legenda</title></head><body><video controls>"
        '<source src="sample.mp4" type="video/mp4">'
        '<track kind="subtitles" src="sub.pt.vtt" srclang="pt"></video></body></html>',
        encoding="utf-8",
    )
    handler = functools.partial(_QuietHandler, directory=str(root))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture
def out_dir(tmp_path: Path) -> Path:
    return tmp_path / "out"
