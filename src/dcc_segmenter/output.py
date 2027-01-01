"""Layer 6: files made from a labelled game: the review sheet and the clips.
(throws.csv is written in pipeline.py.)"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import numpy as np

from . import progress


def review_sheet(game, out_png):
    """One row per throw: delivery frame + target house just before next throw."""
    import cv2
    from .io.layout import TARGET_HOUSE, crop
    from .io.video import GameVideo
    grab = GameVideo(game.video).frame_at
    throws = game.throws

    rows = []
    for i, th in enumerate(progress.each(throws)):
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


def clip_windows(throws) -> list[tuple[float, float]]:
    """(start, stop) in the game video of each throw's clip."""
    out = []
    for i, th in enumerate(throws):
        t = round(th.t, 1)                          # as in throws.csv, so windows can be compared
        nxt = round(throws[i + 1].t, 1) if i + 1 < len(throws) else t + CLIP_MAX
        out.append((max(0.0, t - CLIP_PRE), t + max(CLIP_MIN, min(CLIP_MAX, nxt - CLIP_PRE - t))))
    return out


def clip_names(throws) -> list[str]:
    """E<end>_S<stone>_<team>.mp4, with _2 and so on when that is taken; ""
    for a throw without an end or stone number."""
    out: list[str] = []
    for th in throws:
        if th.end is None or th.stone is None:
            out.append("")
            continue
        base = f"E{th.end:02d}_S{th.stone:02d}_{th.colour or 'unknown'}"
        name, k = f"{base}.mp4", 2
        while name in out:
            name, k = f"{base}_{k}.mp4", k + 1
        out.append(name)
    return out


def cut_clip(video, start: float, stop: float, dest):
    """video: a file, or the private address of a stored one."""
    online = str(video).startswith("https://")
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", *(["-rw_timeout", "20000000"] if online else []),
                    "-ss", f"{start:.2f}", "-i", str(video), "-t", f"{stop - start:.2f}", "-c", "copy", "-an",
                    str(dest)], check=True, stderr=subprocess.DEVNULL if online else None, timeout=180)


def export_clips(game, clip_dir, before=()):
    """One clip per throw of the game (stream copy, so the start snaps to the
    previous keyframe: a second or two early at most). Sets each throw's
    `clip`. before: the throws the clips now in clip_dir were made for; one
    covering the same stretch of video is renamed instead of cut again. The
    old clips stay until all new ones are ready."""
    clip_dir = Path(clip_dir)
    clip_dir.mkdir(parents=True, exist_ok=True)
    fresh = clip_dir.with_name(clip_dir.name + ".new")
    shutil.rmtree(fresh, ignore_errors=True)
    fresh.mkdir()
    old = [t for t in before if not t.suspect]
    have = {w: t.clip for w, t in zip(clip_windows(old), old) if t.clip and (clip_dir / t.clip).exists()}
    real = [t for t in game.throws if not t.suspect]
    keep = {}                                       # old clip -> new name
    for th, (start, stop), name in progress.each(zip(real, clip_windows(real), clip_names(real))):
        th.clip = name
        if not name:
            continue
        if (start, stop) in have:
            keep[have.pop((start, stop))] = name
            continue
        cut_clip(game.video, start, stop, fresh / name)
    for o, name in keep.items():
        (clip_dir / o).rename(fresh / name)
    for o in clip_dir.glob("*.mp4"):
        o.unlink()
    for f in fresh.iterdir():
        f.rename(clip_dir / f.name)
    fresh.rmdir()
