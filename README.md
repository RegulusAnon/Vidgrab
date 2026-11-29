<div align="center">

# 🎬 VidGrab

**Download videos from almost any site — a modern web UI plus a command-line tool.**
YouTube · Instagram · TikTok · X/Twitter · Facebook · Reddit · Twitch · Vimeo · Dailymotion · and 1,800+ more sites via [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [gallery-dl](https://github.com/mikf/gallery-dl).

[![CI](https://github.com/RegulusAnon/vidgrab/actions/workflows/ci.yml/badge.svg)](https://github.com/RegulusAnon/vidgrab/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Docker](https://img.shields.io/badge/docker-ready-2496ED)

🇺🇸 English · [🇧🇷 Português](README.pt-BR.md)

<img src="docs/screenshot.png" alt="VidGrab web interface" width="720">

</div>

> [!WARNING]
> **Personal use only.** You alone are responsible for complying with each platform's terms of service and the copyright laws of your country. Adult content is **strictly for people 18 and older**. Files are processed temporarily and deleted from the server automatically. Read the full [legal notice](DISCLAIMER.md).

---

## Contents

- [Features](#features)
- [Quick start](#quick-start)
- [Usage — web interface](#usage--web-interface)
- [Usage — command line (CLI)](#usage--command-line-cli)
- [Configuration](#configuration)
- [Deploy](#deploy)
- [Login-only content (cookies)](#login-only-content-cookies)
- [Keeping yt-dlp up to date](#keeping-yt-dlp-up-to-date)
- [HTTP API](#http-api)
- [Architecture](#architecture)
- [Development](#development)
- [Troubleshooting](#troubleshooting)
- [License](#license)

## Features

| | |
|---|---|
| 🌐 **Any platform** | Everything yt-dlp supports (~1,800 sites, including popular adult sites), with an automatic fallback to gallery-dl for image posts and galleries. |
| 🔎 **Automatic detection** | The platform is recognized as soon as you paste the link, with no network request. |
| 🎚️ **Quality** | Best · 1080p · 720p · 480p · Audio MP3 · Audio M4A. Video comes out as **MP4**, preferring H.264/AAC so it plays everywhere. |
| 📋 **Multiple links and playlists** | Paste several links at once. Playlists have a configurable item limit. Multiple files are delivered as a **.zip** or one by one. |
| 📊 **Real-time progress** | Percentage, speed, size and time left via Server-Sent Events, plus the current processing step (merging audio/video, converting…). |
| 💬 **Subtitles** | Embedded in the MP4 or as a separate `.srt` (languages are configurable). |
| 🕑 **History** | Recent downloads are stored **only in your browser** (web) or in `~/.local/share/vidgrab` (CLI). |
| 🛡️ **Abuse protection** | Per-IP rate limiting, a cap on simultaneous downloads, a maximum queue size, maximum file size and duration, an optional access token, and blocking of private networks (SSRF). |
| ❗ **Clear errors** | Private video, geo-blocked, login required, removed, invalid link, live stream, DRM… each with its own message. |
| 🌍 **English and Portuguese** | The interface, API error messages and CLI are available in both languages. |
| 🔞 **18+ gate** | Age confirmation is required for adult sites (and for videos the platform marks as 18+). It can be disabled entirely. |
| 🧹 **Nothing permanent** | Files sit in a temporary folder and are deleted after 30 minutes (configurable) or right after download. |

## Quick start

### Option 1 — Docker (recommended)

```bash
git clone https://github.com/RegulusAnon/vidgrab.git
cd vidgrab
docker compose up -d --build
```

Open **http://localhost:8000**. The image already includes `ffmpeg` and `deno` (needed for YouTube).

### Option 2 — Local Python

Requirements: **Python 3.10+**, **[ffmpeg](https://ffmpeg.org/download.html)** and, for YouTube, **[Deno](https://docs.deno.com/runtime/getting_started/installation/)** (or Node.js 22+).

```bash
git clone https://github.com/RegulusAnon/vidgrab.git
cd vidgrab
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install .                      # or: pip install -r requirements.txt && pip install -e .

vidgrab doctor                     # checks ffmpeg, deno, yt-dlp...
vidgrab serve --open               # web UI at http://127.0.0.1:8000
```

<details>
<summary>Installing ffmpeg and Deno</summary>

| System | ffmpeg | Deno |
|---|---|---|
| Windows | `winget install Gyan.FFmpeg` | `winget install DenoLand.Deno` |
| macOS | `brew install ffmpeg` | `brew install deno` |
| Debian/Ubuntu | `sudo apt install ffmpeg` | `curl -fsSL https://deno.land/install.sh \| sh` |

</details>

## Usage — web interface

1. Paste one or more links (one per line). The detected platform appears right below.
2. Choose the quality, subtitles, and whether you want the whole playlist.
3. Click **Download** (or press `Ctrl+Enter`). The file is saved automatically when it finishes (turn this off with "Save automatically").

Downloads in progress survive a page reload. The history lives in the browser's `localStorage` and can be cleared at any time. The interface follows the browser language and can be switched between EN and PT in the top-right corner.

<img src="docs/screenshot-mobile.png" alt="Mobile version" width="220">

## Usage — command line (CLI)

```bash
vidgrab https://youtu.be/dQw4w9WgXcQ                     # best quality, current folder
vidgrab -q 720 -o ~/Videos URL1 URL2 URL3                 # several links at 720p
vidgrab -q mp3 https://soundcloud.com/...                 # audio only (MP3)
vidgrab -s embed https://vimeo.com/...                    # embedded subtitles
vidgrab --playlist --max-items 10 "https://www.youtube.com/playlist?list=..."
vidgrab -a links.txt                                      # one link per line
vidgrab info URL                                          # metadata without downloading (--json)
vidgrab history                                           # recent downloads (--clear)
vidgrab serve --host 0.0.0.0 --port 8000                  # web interface
vidgrab doctor                                            # dependency check
```

| Option | Description |
|---|---|
| `-q, --quality` | `best` (default), `1080`, `720`, `480`, `mp3`, `m4a` |
| `-o, --output` | Destination folder (default: current folder) |
| `-s, --subs` | `none` (default), `embed`, `file` |
| `--sub-langs` | Subtitle languages (default `pt.*,en.*`) |
| `-p, --playlist` / `--max-items N` | Download the whole playlist / limit the number of items |
| `--max-filesize 2G` | Skip files larger than this |
| `--cookies cookies.txt` | Cookies for content that requires login |
| `--proxy URL` | HTTP/SOCKS proxy |
| `--yes-adult` | Confirm 18+ without asking (adult sites) |
| `--no-history` | Don't record the download in history |
| `--lang en` | Message language, `en` or `pt` (default: follows `$LANG`) |

It also works as `python -m vidgrab ...`.

## Configuration

Everything is configured through environment variables (see [`.env.example`](.env.example)). With Docker, copy it to `.env`: `cp .env.example .env`.

| Variable | Default | Description |
|---|---|---|
| `VIDGRAB_ACCESS_TOKEN` | *(empty)* | When set, the UI and API require this token. **Use it on public deploys.** |
| `VIDGRAB_FILE_TTL_MINUTES` | `30` | How long a finished file stays on the server |
| `VIDGRAB_DELETE_AFTER_DOWNLOAD` | `false` | Delete the file right after its first download |
| `VIDGRAB_DATA_DIR` | `/tmp/vidgrab` | Temporary folder (wiped on every start) |
| `VIDGRAB_MIN_FREE_SPACE` | `1G` | Refuse new downloads when disk space is low |
| `VIDGRAB_MAX_CONCURRENT_DOWNLOADS` | `3` | Simultaneous downloads (threads) |
| `VIDGRAB_MAX_QUEUE_SIZE` | `50` | Maximum active jobs on the server |
| `VIDGRAB_MAX_ACTIVE_JOBS_PER_IP` | `3` | Active jobs per IP |
| `VIDGRAB_MAX_URLS_PER_REQUEST` | `10` | Links per submission |
| `VIDGRAB_RATE_LIMIT_JOBS` | `10/minute` | Links submitted per IP |
| `VIDGRAB_RATE_LIMIT_INFO` | `30/minute` | Metadata lookups per IP |
| `VIDGRAB_TRUST_PROXY_HEADERS` | `false` | Set `true` behind a reverse proxy (reads `X-Forwarded-For`) |
| `VIDGRAB_BLOCK_PRIVATE_NETWORKS` | `true` | Block URLs pointing to private/local IPs (SSRF protection) |
| `VIDGRAB_MAX_FILESIZE` | `4G` | Maximum size per file (`0` = unlimited) |
| `VIDGRAB_MAX_DURATION` | `14400` | Maximum duration in seconds (`0` = unlimited) |
| `VIDGRAB_MAX_PLAYLIST_ITEMS` | `25` | Maximum items per playlist |
| `VIDGRAB_ALLOW_PLAYLISTS` | `true` | Allow playlists |
| `VIDGRAB_ALLOW_ADULT` | `true` | Allow adult sites (always behind the 18+ confirmation) |
| `VIDGRAB_ALLOW_LIVE` | `false` | Allow live streams (which never "finish") |
| `VIDGRAB_ENABLE_GALLERY_DL` | `true` | Fall back to gallery-dl |
| `VIDGRAB_SUBTITLE_LANGS` | `pt.*,en.*` | Subtitle languages |
| `VIDGRAB_COOKIES_FILE` | *(empty)* | Path to a `cookies.txt` (Netscape format) |
| `VIDGRAB_PROXY` | *(empty)* | Proxy for all requests |
| `VIDGRAB_DEFAULT_LANG` | `pt` | Default language for API messages (`en` or `pt`) |
| `VIDGRAB_CORS_ORIGINS` | *(empty)* | Origins allowed to call the API from another site |
| `VIDGRAB_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`… |

> [!TIP]
> For an English-first instance, set `VIDGRAB_DEFAULT_LANG=en`. The web UI still follows each visitor's browser language.

## Deploy

> [!IMPORTANT]
> Job state lives in memory, so run **a single process/instance** (the default). Concurrency comes from internal threads.
> On any instance reachable from the internet, set **`VIDGRAB_ACCESS_TOKEN`** — otherwise anyone can use your server and your bandwidth.

### VPS with Docker + automatic HTTPS (Caddy)

```bash
cp .env.example .env                  # set VIDGRAB_ACCESS_TOKEN
nano deploy/Caddyfile                 # replace video.example.com with your domain
docker compose -f docker-compose.yml -f deploy/docker-compose.caddy.yml up -d --build
```

### Nginx

Use [`deploy/nginx.conf`](deploy/nginx.conf) (it already disables buffering for SSE and large files) and set `VIDGRAB_TRUST_PROXY_HEADERS=true`.

### PaaS (Render, Railway, Fly.io, Koyeb…)

Any service that builds from a `Dockerfile` works:

- Port: **8000** · Health check: **`/api/health`**
- One instance only; ephemeral disk is enough.
- Set `VIDGRAB_ACCESS_TOKEN` and `VIDGRAB_TRUST_PROXY_HEADERS=true`.
- Watch out for the platform's request timeouts on very large files, and for bandwidth usage.

> [!NOTE]
> Platforms such as YouTube and Instagram often block data-center IPs ("confirm you're not a bot"). This rarely happens at home; on a server you may need [cookies](#login-only-content-cookies) or a residential proxy (`VIDGRAB_PROXY`).

### Without Docker (systemd)

```ini
# /etc/systemd/system/vidgrab.service
[Unit]
Description=VidGrab
After=network-online.target

[Service]
User=vidgrab
EnvironmentFile=/opt/vidgrab/.env
ExecStart=/opt/vidgrab/.venv/bin/vidgrab serve --host 127.0.0.1 --port 8000
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

## Login-only content (cookies)

Some content (private posts you're allowed to see, age-restricted videos, Instagram from a server) requires a logged-in session.

1. Export the site's cookies in **Netscape `cookies.txt`** format (for example with the "Get cookies.txt LOCALLY" browser extension).
2. CLI: `vidgrab --cookies cookies.txt URL`
   Docker: uncomment the `./cookies.txt:/config/cookies.txt:ro` volume in `docker-compose.yml` and set `VIDGRAB_COOKIES_FILE=/config/cookies.txt`.

> [!CAUTION]
> Cookies give access to your account. Use a **secondary account**, never publish the file (it's already in `.gitignore`), and don't use cookies on public instances — every user would be using your account.

## Keeping yt-dlp up to date

Sites change all the time and yt-dlp keeps up with frequent releases. If something stops working, **update first**:

```bash
./scripts/update-ytdlp.sh                                        # local install
docker compose build --pull --no-cache && docker compose up -d   # Docker
```

The [`update-ytdlp.yml`](.github/workflows/update-ytdlp.yml) workflow opens a weekly PR with the latest yt-dlp version.

## HTTP API

Interactive docs are at **`/api/docs`** (OpenAPI). If a token is configured, send it in the `X-Access-Token` header (or `?token=`). Add `?lang=en` (or an `Accept-Language: en` header) for English messages.

| Method | Route | Description |
|---|---|---|
| `GET` | `/api/health` | Status and dependencies |
| `GET` | `/api/config` | Public settings (limits, qualities…) |
| `POST` | `/api/detect` | `{"urls": [...]}` → platform of each link (offline) |
| `POST` | `/api/info` | `{"url": "...", "playlist": false}` → title, thumbnail, duration… |
| `POST` | `/api/jobs` | `{"urls": [...], "quality": "720", "subtitles": "none", "playlist": false, "adult_confirmed": false}` |
| `GET` | `/api/jobs/{id}` | Job state |
| `GET` | `/api/jobs/{id}/events` | Real-time progress (Server-Sent Events) |
| `POST` | `/api/jobs/{id}/cancel` | Cancel |
| `DELETE` | `/api/jobs/{id}` | Cancel and delete the files |
| `GET` | `/api/jobs/{id}/file` | Download the file (or a `.zip` if there are several) |
| `GET` | `/api/jobs/{id}/files/{n}` | Download one specific file |

```bash
curl -s -X POST "localhost:8000/api/jobs?lang=en" -H 'Content-Type: application/json' \
  -d '{"urls":["https://vimeo.com/76979871"],"quality":"720"}'
# → {"results":[{"url":"...","job":{"id":"3f2c…","status":"queued",…}}]}
curl -s localhost:8000/api/jobs/3f2c…            # poll until "status":"done"
curl -OJ localhost:8000/api/jobs/3f2c…/file       # saves with the original file name
```

Errors always look like `{"error": {"code": "private", "message": "…", "detail": "…"}}`. Codes: `invalid_url`, `blocked_url`, `unsupported`, `private`, `geo_blocked`, `login_required`, `age_restricted`, `bot_check`, `unavailable`, `copyright`, `drm`, `live`, `no_media`, `format_unavailable`, `too_large`, `too_long`, `upstream_rate_limited`, `network`, `ffmpeg_missing`, `adult_confirmation_required`, `adult_disabled`, `playlists_disabled`, `rate_limited`, `queue_full`, `too_many_active`, `disk_full`, `too_many_urls`, `unauthorized`, `not_found`, `expired`, `cancelled`, `unknown`.

## Architecture

```
src/vidgrab/
├── config.py       # Settings from VIDGRAB_* environment variables
├── platforms.py    # Offline detection: curated table → yt-dlp extractors → gallery-dl
├── downloader.py   # Download engine (yt-dlp + gallery-dl fallback), progress, cancellation
├── errors.py       # Error codes + classification of yt-dlp messages
├── i18n.py         # Server-side EN/PT messages
├── netguard.py     # URL validation and SSRF protection
├── ratelimit.py    # Rate limiter (sliding window, in memory)
├── jobs.py         # Threaded job queue, temporary files, automatic cleanup
├── cli.py          # Command line (argparse + rich)
└── web/
    ├── app.py      # FastAPI: JSON API + SSE + static files
    └── static/     # index.html, app.js, i18n.js, style.css (no build step, no dependencies)
```

Flow: `POST /api/jobs` → validation (URL, SSRF, 18+, limits) → `JobManager` queues the job → a worker thread calls `Downloader.download()` in a folder dedicated to that job → yt-dlp hooks update the progress → the browser receives it via SSE → the file is served → cleanup after the TTL.

## Development

```bash
pip install -e ".[dev]"
pytest                          # ~100 tests; end-to-end ones use a local HTTP server + ffmpeg
ruff check src tests && ruff format src tests
vidgrab serve --reload          # reloads when you edit the code
```

Contributions are very welcome — see [CONTRIBUTING.md](CONTRIBUTING.md). Every new UI string must exist in both **en** and **pt**.

## Troubleshooting

| Symptom | What to do |
|---|---|
| Something that used to work stopped working | Update yt-dlp (see above). That fixes 90% of cases. |
| YouTube: "confirm you're not a bot" / missing formats | Install **Deno** (check with `vidgrab doctor`) and update yt-dlp; on servers, use cookies or a proxy. |
| "ffmpeg is not installed" | Install ffmpeg and check with `vidgrab doctor`. |
| 4K video won't open in QuickTime/on a TV | Above 1080p there's usually only VP9/AV1. Choose 1080p for maximum compatibility (H.264). |
| Instagram/Facebook ask for login | Configure cookies (see above). |
| Geo-blocked | The content isn't available in the **server's** country. Use `VIDGRAB_PROXY`. |
| Progress doesn't show behind a proxy | Disable buffering for `/api/jobs/*/events` (already done in `deploy/nginx.conf` and `deploy/Caddyfile`). |

## License

[MIT](LICENSE). VidGrab is not affiliated with any of the platforms mentioned; all trademarks belong to their owners. See the [legal notice](DISCLAIMER.md).

Created by [RegulusAnon](https://github.com/RegulusAnon). Built with ❤️ on the shoulders of [yt-dlp](https://github.com/yt-dlp/yt-dlp), [gallery-dl](https://github.com/mikf/gallery-dl), [FastAPI](https://fastapi.tiangolo.com/) and [ffmpeg](https://ffmpeg.org/).
