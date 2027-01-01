# dcc-segmenter: web app and hourly replay processing in one image.
#
#   docker compose up -d                       # web app on http://localhost:8765
#   docker compose --profile schedule up -d    # also process config/schedule.toml hourly
#   docker compose run --rm web rclone config  # connect the video store (see README)
#
# The React frontend is prebuilt and committed (src/dcc_segmenter/web/static),
# so no Node stage is needed.

# yt-dlp needs a JavaScript runtime to solve YouTube's challenges; deno is its default.
FROM denoland/deno:bin AS deno
# rclone keeps videos and backups in cloud storage (the `video_store` setting).
FROM rclone/rclone:latest AS rclone

FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg tzdata ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY --from=deno /deno /usr/local/bin/deno
COPY --from=rclone /usr/local/bin/rclone /usr/local/bin/rclone

WORKDIR /opt/dcc-segmenter
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir ".[web]"

# Draw times in configs and the web form are club-local time.
ENV TZ=America/Detroit \
    PYTHONUNBUFFERED=1 \
    RCLONE_CONFIG=/data/rclone/rclone.conf

RUN mkdir -p /data/games /data/config /data/rclone
# The entrypoint starts as root, makes /data/games writable, then runs
# dcc-segment as the folder's owner (see docker-entrypoint.sh).
COPY --chmod=755 docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
# output_dir "games" in configs resolves to /data/games (the mounted volume)
WORKDIR /data

EXPOSE 8765
HEALTHCHECK --interval=60s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/games', timeout=4)"

ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["web", "--host", "0.0.0.0", "--no-browser"]
