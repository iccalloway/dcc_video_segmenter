#!/bin/sh
# Start as root only long enough to make /data/games writable, then run
# dcc-segment as the user who owns that folder on the host, so results are
# yours (not root's) and no manual chown is needed.
#
# - games/ owned by you: run as your user ID.
# - games/ owned by root (Docker creates a missing bind-mount folder as root):
#   hand it to PUID:PGID (default 1000:1000), then run as that.
# - Container started with `user:` set (not root): run as is.
set -e

if [ "$(id -u)" != 0 ]; then
    exec dcc-segment "$@"
fi

mkdir -p /data/games
uid=$(stat -c %u /data/games)
gid=$(stat -c %g /data/games)
if [ "$uid" = 0 ]; then
    uid=${PUID:-1000}
    gid=${PGID:-1000}
    chown -R "$uid:$gid" /data/games
fi

# yt-dlp and deno keep caches under $HOME; the host user may have no home here.
export HOME=/tmp/dcc-home
mkdir -p "$HOME"
chown "$uid:$gid" "$HOME"

exec setpriv --reuid="$uid" --regid="$gid" --clear-groups dcc-segment "$@"
