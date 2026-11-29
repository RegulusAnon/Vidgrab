"""Web API tests with a fake downloader (fast, deterministic, offline)."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vidgrab.config import Settings
from vidgrab.downloader import Downloader, DownloadOptions, DownloadResult, MediaInfo, ProgressUpdate
from vidgrab.errors import ErrorCode, VidgrabError
from vidgrab.web.app import create_app


class FakeDownloader(Downloader):
    """Writes small files instead of hitting the network. Behaviour depends on the URL."""

    def __init__(self) -> None:
        self.release = threading.Event()
        self.release.set()
        self.last_options: DownloadOptions | None = None

    def probe(self, url: str, opts: DownloadOptions | None = None) -> MediaInfo:
        return MediaInfo(title="Fake title", url=url, thumbnail="https://img.example/t.jpg", duration=42)

    def download(self, url, out_dir, opts, on_progress=None, cancel_event=None):  # type: ignore[no-untyped-def]
        self.last_options = opts
        emit = on_progress or (lambda _u: None)
        emit(ProgressUpdate(status="fetching"))
        if "private" in url:
            raise VidgrabError(ErrorCode.PRIVATE, "Private video")
        while not self.release.wait(0.05):
            if cancel_event is not None and cancel_event.is_set():
                raise VidgrabError(ErrorCode.CANCELLED)
        out_dir.mkdir(parents=True, exist_ok=True)
        count = 3 if "playlist" in url else 1
        files = []
        for i in range(count):
            emit(
                ProgressUpdate(
                    status="downloading",
                    percent=(i + 1) / count * 100,
                    item_index=i + 1,
                    item_count=count,
                    title="Fake title",
                    downloaded_bytes=10,
                    total_bytes=10,
                )
            )
            path = out_dir / f"Fake título {i}.mp4"
            path.write_bytes(b"x" * (100 + i))
            files.append(path)
        return DownloadResult(files=files, title="Fake título", total_items=count)


def make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    base = dict(
        data_dir=tmp_path / "data",
        block_private_networks=False,
        min_free_space=0,
        rate_limit_jobs=(100, 60),
        rate_limit_info=(100, 60),
        max_active_jobs_per_ip=10,
    )
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


@pytest.fixture
def fake() -> FakeDownloader:
    return FakeDownloader()


@pytest.fixture
def client(tmp_path: Path, fake: FakeDownloader) -> Iterator[TestClient]:
    with TestClient(create_app(make_settings(tmp_path), fake)) as c:
        yield c


def wait_done(client: TestClient, job_id: str, timeout: float = 5) -> dict[str, Any]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("done", "error", "cancelled"):
            return job
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def submit(client: TestClient, *urls: str, **extra: Any) -> list[dict[str, Any]]:
    r = client.post("/api/jobs", json={"urls": list(urls), **extra})
    assert r.status_code == 202, r.text
    return r.json()["results"]


# ---- basics -------------------------------------------------------------------
def test_index_and_static(client: TestClient) -> None:
    r = client.get("/")
    assert r.status_code == 200 and "VidGrab" in r.text
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert client.get("/static/app.js").status_code == 200


def test_health_and_config(client: TestClient) -> None:
    assert client.get("/api/health").json()["status"] == "ok"
    cfg = client.get("/api/config").json()
    assert cfg["auth_required"] is False and "audio_mp3" in cfg["qualities"]


def test_detect(client: TestClient) -> None:
    r = client.post("/api/detect", json={"urls": ["https://youtu.be/abc", "ftp://x", "https://www.xnxx.com/v"]})
    results = r.json()["results"]
    assert results[0]["platform"]["key"] == "youtube"
    assert results[1]["valid"] is False
    assert results[2]["platform"]["adult"] is True


def test_info(client: TestClient) -> None:
    r = client.post("/api/info", json={"url": "https://www.youtube.com/watch?v=abc"})
    assert r.status_code == 200
    body = r.json()
    assert body["title"] == "Fake title" and body["platform"]["key"] == "youtube" and body["adult"] is False


# ---- jobs ---------------------------------------------------------------------
def test_job_lifecycle_and_file(client: TestClient, fake: FakeDownloader) -> None:
    [result] = submit(client, "https://www.youtube.com/watch?v=abc", quality="720", subtitles="file")
    job = wait_done(client, result["job"]["id"])
    assert job["status"] == "done" and job["percent"] == 100
    assert job["files"][0]["name"].endswith(".mp4")
    assert fake.last_options and fake.last_options.quality == "720" and fake.last_options.subtitles == "file"
    r = client.get(f"/api/jobs/{job['id']}/file")
    assert r.status_code == 200 and len(r.content) == 100
    assert "attachment" in r.headers["content-disposition"]
    assert client.get(f"/api/jobs/{job['id']}/files/0").status_code == 200
    assert client.get(f"/api/jobs/{job['id']}/files/9").status_code == 404


def test_playlist_zip(client: TestClient) -> None:
    [result] = submit(client, "https://www.youtube.com/playlist?list=abc", playlist=True)
    job = wait_done(client, result["job"]["id"])
    assert len(job["files"]) == 3
    r = client.get(f"/api/jobs/{job['id']}/file")
    assert r.status_code == 200 and r.content[:2] == b"PK"
    assert ".zip" in r.headers["content-disposition"]


def test_multiple_urls_mixed(client: TestClient) -> None:
    results = submit(client, "https://vimeo.com/1", "not a url", "https://vimeo.com/private")
    assert "job" in results[0]
    assert results[1]["error"]["code"] == "invalid_url"
    job = wait_done(client, results[2]["job"]["id"])
    assert job["status"] == "error" and job["error"]["code"] == "private"
    assert "privado" in job["error"]["message"]  # default language is Portuguese


def test_error_messages_in_english(client: TestClient) -> None:
    [result] = submit(client, "https://vimeo.com/private")
    job = wait_done(client, result["job"]["id"])
    r = client.get(f"/api/jobs/{job['id']}?lang=en")
    assert "private" in r.json()["error"]["message"].lower()


def test_adult_requires_confirmation(client: TestClient) -> None:
    [result] = submit(client, "https://www.pornhub.com/view_video.php?viewkey=1")
    assert result["error"]["code"] == "adult_confirmation_required"
    [result] = submit(client, "https://www.pornhub.com/view_video.php?viewkey=1", adult_confirmed=True)
    assert wait_done(client, result["job"]["id"])["status"] == "done"


def test_adult_disabled(tmp_path: Path, fake: FakeDownloader) -> None:
    with TestClient(create_app(make_settings(tmp_path, allow_adult=False), fake)) as c:
        [result] = submit(c, "https://www.xvideos.com/video1/x", adult_confirmed=True)
        assert result["error"]["code"] == "adult_disabled"


def test_cancel_and_delete(client: TestClient, fake: FakeDownloader) -> None:
    fake.release.clear()
    [result] = submit(client, "https://vimeo.com/1")
    job_id = result["job"]["id"]
    assert client.post(f"/api/jobs/{job_id}/cancel").status_code == 200
    assert wait_done(client, job_id)["status"] == "cancelled"
    assert client.delete(f"/api/jobs/{job_id}").json() == {"deleted": True}
    assert client.get(f"/api/jobs/{job_id}").status_code == 404


def test_sse_stream(client: TestClient) -> None:
    [result] = submit(client, "https://vimeo.com/1")
    wait_done(client, result["job"]["id"])
    with client.stream("GET", f"/api/jobs/{result['job']['id']}/events") as r:
        body = "".join(r.iter_text())
    assert '"status": "done"' in body and "event: end" in body


def test_expiry(client: TestClient) -> None:
    [result] = submit(client, "https://vimeo.com/1")
    job = wait_done(client, result["job"]["id"])
    manager = client.app.state.manager  # type: ignore[attr-defined]
    manager.cleanup_once(now=time.time() + 31 * 60)
    assert client.get(f"/api/jobs/{job['id']}").json()["expired"] is True
    r = client.get(f"/api/jobs/{job['id']}/file")
    assert r.status_code == 410 and r.json()["error"]["code"] == "expired"
    manager.cleanup_once(now=time.time() + 2 * 3600)
    assert client.get(f"/api/jobs/{job['id']}").status_code == 404


# ---- protection ---------------------------------------------------------------
def test_validation_errors(client: TestClient) -> None:
    assert client.post("/api/jobs", json={"urls": []}).status_code == 422
    assert client.post("/api/jobs", json={"urls": ["https://a.com"], "quality": "8k"}).status_code == 422
    r = client.post("/api/jobs", json={"urls": [f"https://vimeo.com/{i}" for i in range(11)]})
    assert r.status_code == 400 and r.json()["error"]["code"] == "too_many_urls"


def test_rate_limit(tmp_path: Path, fake: FakeDownloader) -> None:
    with TestClient(create_app(make_settings(tmp_path, rate_limit_jobs=(2, 60)), fake)) as c:
        submit(c, "https://vimeo.com/1", "https://vimeo.com/2")
        r = c.post("/api/jobs", json={"urls": ["https://vimeo.com/3"]})
        assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited"
        assert int(r.headers["retry-after"]) > 0


def test_active_jobs_per_ip(tmp_path: Path, fake: FakeDownloader) -> None:
    fake.release.clear()
    with TestClient(create_app(make_settings(tmp_path, max_active_jobs_per_ip=1), fake)) as c:
        results = submit(c, "https://vimeo.com/1", "https://vimeo.com/2")
        assert "job" in results[0] and results[1]["error"]["code"] == "too_many_active"
        fake.release.set()


def test_access_token(tmp_path: Path, fake: FakeDownloader) -> None:
    with TestClient(create_app(make_settings(tmp_path, access_token="s3cret"), fake)) as c:
        assert c.get("/api/config").json()["auth_required"] is True
        assert c.post("/api/jobs", json={"urls": ["https://vimeo.com/1"]}).status_code == 401
        assert c.get("/api/auth/check", headers={"X-Access-Token": "nope"}).status_code == 401
        r = c.post("/api/jobs", json={"urls": ["https://vimeo.com/1"]}, headers={"X-Access-Token": "s3cret"})
        job_id = r.json()["results"][0]["job"]["id"]
        assert c.get(f"/api/jobs/{job_id}?token=s3cret").status_code == 200


def test_ssrf_blocked(tmp_path: Path, fake: FakeDownloader) -> None:
    with TestClient(create_app(make_settings(tmp_path, block_private_networks=True), fake)) as c:
        [result] = submit(c, "http://169.254.169.254/latest/meta-data/")
        assert result["error"]["code"] == "blocked_url"
        r = c.post("/api/info", json={"url": "http://127.0.0.1:22/"})
        assert r.status_code == 400 and r.json()["error"]["code"] == "blocked_url"


def test_delete_after_download(tmp_path: Path, fake: FakeDownloader) -> None:
    with TestClient(create_app(make_settings(tmp_path, delete_after_download=True), fake)) as c:
        [result] = submit(c, "https://vimeo.com/1")
        job = wait_done(c, result["job"]["id"])
        assert c.get(f"/api/jobs/{job['id']}/file").status_code == 200
        assert c.get(f"/api/jobs/{job['id']}/file").status_code == 410
