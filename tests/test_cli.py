from __future__ import annotations

from pathlib import Path

import pytest

from vidgrab import cli

from .conftest import requires_ffmpeg


def test_normalize_argv_shortcut() -> None:
    assert cli._normalize_argv(["https://youtu.be/x"]) == ["download", "https://youtu.be/x"]
    assert cli._normalize_argv(["--lang", "en", "https://a.b/c"]) == ["--lang", "en", "download", "https://a.b/c"]
    assert cli._normalize_argv(["info", "https://a.b/c"]) == ["info", "https://a.b/c"]
    assert cli._normalize_argv(["--version"]) == ["--version"]
    assert cli._normalize_argv([]) == []


def test_history_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    cli.add_history({"url": "https://a.b/1", "title": "one"})
    cli.add_history({"url": "https://a.b/2", "title": "two"})
    cli.add_history({"url": "https://a.b/1", "title": "one again"})
    items = cli.load_history()
    assert [i["title"] for i in items] == ["one again", "two"]
    assert cli.main(["history", "--clear"]) == 0
    assert cli.load_history() == []


def test_invalid_quality(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["download", "-q", "8k", "https://a.b/c"]) == 2


def test_adult_needs_flag_when_not_interactive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    code = cli.main(["--lang", "en", "download", "-o", str(tmp_path), "https://www.xnxx.com/video-1/x"])
    assert code == 1


@requires_ffmpeg
def test_cli_download_end_to_end(media_server: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    out = tmp_path / "videos"
    assert cli.main(["-q", "mp3", "-o", str(out), f"{media_server}/page.html"]) == 0
    files = list(out.iterdir())
    assert len(files) == 1 and files[0].suffix == ".mp3"  # temp work folder removed
    assert cli.load_history()[0]["quality"] == "audio_mp3"
