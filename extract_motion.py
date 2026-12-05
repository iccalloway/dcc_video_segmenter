"""Sample the video at 5 fps and record per-panel motion features.

    python extract_motion.py VIDEO OUT.npy

Columns:
  0        time (s)
  1..12    fraction of changed pixels, 4 panels x 3 bands (top/mid/bottom),
           panel order as in layout.PANELS
  13, 14   end_blue / end_red: motion-weighted vertical centroid of changed
           pixels in the lower 2/3 of the panel (0 = top, 1 = bottom), NaN
           when almost nothing moved. Its slope tells whether people are
           moving away from the camera (up: a throw going down the sheet) or
           toward it (down: walking back to the hack).
Frames are decoded by ffmpeg (multithreaded, scaled to 640x360 grey).
"""
import subprocess, sys
import numpy as np
from layout import crop, PANELS

FPS = 5
W, H = 640, 360


def frames(path):
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-i", path,
           "-vf", f"fps={FPS},scale={W}:{H}", "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=W * H * 8)
    n = 0
    while True:
        buf = p.stdout.read(W * H)
        if len(buf) < W * H:
            break
        yield n / FPS, np.frombuffer(buf, np.uint8).reshape(H, W)
        n += 1
    p.wait()


def main(path, out):
    import cv2
    prev, rows = {}, []
    for t, g in frames(path):
        g = cv2.GaussianBlur(g, (5, 5), 0)
        r = [t]
        cents = []
        for name in PANELS:
            c = crop(g, name).astype(np.int16)
            h = c.shape[0]
            d = np.abs(c - prev[name]) > 20 if name in prev else np.zeros(c.shape, bool)
            for band in (slice(0, h // 3), slice(h // 3, 2 * h // 3), slice(2 * h // 3, h)):
                r.append(float(d[band].mean()))
            if name.startswith("end_"):
                low = d[h // 3:]
                ys = low.sum(1)
                tot = ys.sum()
                cents.append(float((ys * np.arange(len(ys))).sum() / tot / len(ys)) if tot > 150 else np.nan)
            prev[name] = c
        rows.append(r + cents)
    np.save(out, np.array(rows))
    print(len(rows), "samples")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
