"""Layer 6: files made from a labelled game: the review sheet and the clips.
(throws.csv is written in pipeline.py.)"""
from __future__ import annotations

import os
import subprocess

import numpy as np


def review_sheet(game, out_png):
    """One row per throw: delivery frame + target house just before next throw."""
    import cv2
    from .io.layout import TARGET_HOUSE, crop
    from .io.video import GameVideo
    grab = GameVideo(game.video).frame_at
    throws = game.throws

    rows = []
    for i, th in enumerate(throws):
        nxt = throws[i + 1].t if i + 1 < len(throws) else th.t + 40
        settle = min(nxt - 3, th.t + 45)
        f0, f1 = grab(th.t + 1), grab(settle)
        while f1 is None and settle > th.t + 5:  # past end of video
            settle -= 5
            f1 = grab(settle)
        if f0 is None or f1 is None:
            continue
        # the end camera behind the thrower, looking down the sheet at the target
        near = "end_blue" if th.toward == "to_scoreboard_end" else "end_red"
        house = TARGET_HOUSE[th.toward]
        a = cv2.resize(crop(f0, near), (320, 414))
        h = crop(f1, house)
        h = cv2.resize(h, (int(h.shape[1] * 414 / h.shape[0]), 414))
        row = np.hstack([a, h])
        label = f"E{th.end} S{th.stone} {th.colour or ''}  {th.timestamp}"
        cv2.rectangle(row, (0, 0), (row.shape[1], 30), (0, 0, 0), -1)
        cv2.putText(row, label, (6, 21), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
        rows.append(row)
    if not rows:
        return
    w = max(r.shape[1] for r in rows)
    rows = [np.pad(r, ((0, 0), (0, w - r.shape[1]), (0, 0))) for r in rows]
    cols = 8
    while len(rows) % cols:
        rows.append(np.zeros_like(rows[0]))
    grid = np.vstack([np.hstack(rows[i:i + cols]) for i in range(0, len(rows), cols)])
    cv2.imwrite(out_png, grid)


CLIP_PRE, CLIP_MAX, CLIP_MIN = 5.0, 40.0, 20.0   # s before delivery / max / min length


def export_clips(game, clip_dir):
    """One clip per throw of the game: E<end>_S<stone>_<team>.mp4 (stream copy,
    so the start snaps to the previous keyframe: a second or two early at
    most). Sets each throw's `clip`."""
    os.makedirs(clip_dir, exist_ok=True)
    real = [t for t in game.throws if not t.suspect]
    for i, th in enumerate(real):
        nxt = real[i + 1].t if i + 1 < len(real) else th.t + CLIP_MAX
        start = max(0.0, th.t - CLIP_PRE)
        stop = th.t + max(CLIP_MIN, min(CLIP_MAX, nxt - CLIP_PRE - th.t))
        name = f"E{th.end:02d}_S{th.stone:02d}_{th.colour or 'unknown'}.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{start:.2f}",
                        "-i", str(game.video), "-t", f"{stop - start:.2f}", "-c", "copy", "-an",
                        os.path.join(clip_dir, name)], check=True)
        th.clip = name
