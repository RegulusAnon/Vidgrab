# Deno is the JavaScript runtime yt-dlp uses to solve YouTube's JS challenges.
# Bump with: docker build --build-arg DENO_VERSION=x.y.z .
ARG DENO_VERSION=2.9.8
FROM denoland/deno:bin-${DENO_VERSION} AS deno

FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    VIDGRAB_DATA_DIR=/data \
    VIDGRAB_HOST=0.0.0.0 \
    VIDGRAB_PORT=8000

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg ca-certificates tini \
 && rm -rf /var/lib/apt/lists/*

COPY --from=deno /deno /usr/local/bin/deno

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install . \
 && useradd --create-home --uid 10001 vidgrab \
 && mkdir -p /data \
 && chown vidgrab:vidgrab /data

USER vidgrab
# Deno caches compiled code here; keep it inside the user's home.
ENV DENO_DIR=/home/vidgrab/.cache/deno

EXPOSE 8000
VOLUME ["/data"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"

ENTRYPOINT ["tini", "--"]
CMD ["vidgrab", "serve", "--host", "0.0.0.0", "--port", "8000"]
