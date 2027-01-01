#!/bin/sh
# Start as root only long enough to make /data/games writable, then run
# dcc-segment as the user who owns that folder on the host, so results are
# yours (not root's) and no manual chown is needed.
#
# - games/ owned by you: run as your user ID.
# - games/ owned by root (Docker creates a missing bind-mount folder as root):
#   hand it to PUID:PGID (default 1000:1000), then run as that.
# - Container started with `user:` set (not root): run as is.
#
# `rclone ...` arguments run rclone instead (e.g. `rclone config` to add the
# key of the video store), as the same user, so the file in /data/rclone is yours.
set -e

cmd=dcc-segment
if [ "$1" = rclone ]; then
    cmd=rclone
    shift
fi

if [ "$(id -u)" != 0 ]; then
    exec "$cmd" "$@"
fi

mkdir -p /data/games
uid=$(stat -c %u /data/games)
gid=$(stat -c %g /data/games)
if [ "$uid" = 0 ]; then
    uid=${PUID:-1000}
    gid=${PGID:-1000}
    chown -R "$uid:$gid" /data/games
fi

# rclone.conf holds the Drive sign-in; rclone rewrites it when the token is
# renewed, so it must be writable by the user we run as.
mkdir -p /data/rclone
chown -R "$uid:$gid" /data/rclone

# The Label tab saves hand-checked throws here.
mkdir -p /data/labels
chown -R "$uid:$gid" /data/labels

# yt-dlp and deno keep caches under $HOME; the host user may have no home here.
export HOME=/tmp/dcc-home
mkdir -p "$HOME"
chown "$uid:$gid" "$HOME"

exec setpriv --reuid="$uid" --regid="$gid" --clear-groups "$cmd" "$@"
