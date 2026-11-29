#!/usr/bin/env sh
# Update yt-dlp (and gallery-dl) — run this whenever a site stops working.
#   Local install:  ./scripts/update-ytdlp.sh
#   Docker:         docker compose build --pull --no-cache && docker compose up -d
set -eu
python -m pip install -U "yt-dlp[default]" gallery-dl
python -m vidgrab doctor
