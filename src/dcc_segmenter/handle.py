"""Which colour is the stone being thrown? Look at it directly.

Right after release the stone slides toward the camera at the delivery end
(right panel for throws to the scoreboard end, left panel for throws to the
window end), across bare white ice, handle up. Handle-coloured blobs that
sit on top of a dark granite body are stones; big red/yellow regions
(clothing) and blobs with no granite under them (broom heads) are not.
Votes are summed over the first seconds of the delivery.
"""
import cv2
import numpy as np
from .io.layout import crop

def candidates(panel):
    """[(colour, x, y, w, h)]: stone-shaped objects on the ice and the colour
    of their handle. A stone is a compact blob wider than it is tall
    (people are taller than wide); its top half holds the handle colour.
    Objects showing neither colour (shoes, broom pads) give no vote."""
    H, W = panel.shape[:2]
    s = H / 720
    hsv = cv2.cvtColor(panel, cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[..., 0].astype(int), hsv[..., 1].astype(int), hsv[..., 2].astype(int)
    ice = (val > 135) & (sat < 45)
    obj = (~ice).astype(np.uint8)
    obj[: int(0.42 * H)] = 0                      # far house, benches, stored stones
    obj[:, : int(0.08 * W)] = 0
    obj[:, int(0.92 * W):] = 0
    obj = cv2.morphologyEx(obj, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    red = ((hue >= 160) | (hue <= 4)) & (sat >= 40) & (val >= 60)   # not orange brooms
    yel = (hue >= 18) & (hue <= 35) & (sat >= 70) & (val >= 90)
    n, lab, st, _ = cv2.connectedComponentsWithStats(obj)
    out = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if not (12 * s <= w <= 110 * s and 8 * s <= h <= 75 * s):
            continue
        if not (0.9 <= w / h <= 2.6) or a < 0.45 * w * h:
            continue
        # on bare ice: ice just above and below (not a sleeve on a body)
        m = max(2, h // 3)
        above, below = ice[max(0, y - m):y, x:x + w], ice[y + h:y + h + m, x:x + w]
        if not above.size or not below.size or above.mean() < 0.45 or below.mean() < 0.45:
            continue
        # nothing dark (legs) in the lane just ahead of it: rules out hands
        # and grips held against a light sweater
        ahead = val[y + h:y + 4 * h, x:x + w]
        if ahead.size and (ahead < 90).mean() > 0.25:
            continue
        # granite: grey body in the lower half (broom heads have none)
        low = lab[y + h // 2:y + h, x:x + w] == i
        grey = (val[y + h // 2:y + h, x:x + w] < 130) & (sat[y + h // 2:y + h, x:x + w] < 70)
        if not low.any() or (grey & low).sum() < 0.3 * low.sum():
            continue
        top = lab[y:y + max(2, h // 2), x:x + w] == i
        nr = int((red[y:y + max(2, h // 2), x:x + w] & top).sum())
        ny = int((yel[y:y + max(2, h // 2), x:x + w] & top).sum())
        need = max(4, 0.06 * top.sum())
        if nr >= need and nr > 2 * ny:
            out.append(("red", int(x), int(y), int(w), int(h)))
        elif ny >= need and ny > 2 * nr:
            out.append(("yellow", int(x), int(y), int(w), int(h)))
    return out


def throw_colour(video, t, direction, secs=(0.5, 9.0), step=0.5):
    """('yellow'|'red'|None, yellow_votes, red_votes) for the stone thrown at t.
    Objects that stay put across the frames (parked stones, the button) are
    ignored: the delivered stone is moving."""
    panel = "end_red" if direction == "to_scoreboard_end" else "end_blue"
    frames = []
    for f in video.frames_at([t + dt for dt in np.arange(*secs, step)]):
        if f is not None:
            c = crop(f, panel)
            frames.append((c.shape, candidates(c)))
    if not frames:
        return None, 0, 0
    (H, W, _), _ = frames[0]
    pts = [(x + w / 2, y + h / 2) for _, cs in frames for _, x, y, w, h in cs]

    def static(cx, cy):
        near = sum(1 for px, py in pts if abs(px - cx) < 0.02 * W and abs(py - cy) < 0.015 * H)
        return near >= max(3, 0.4 * len(frames))

    votes = {"red": 0, "yellow": 0}
    for _, cs in frames:
        seen = {col for col, x, y, w, h in cs if not static(x + w / 2, y + h / 2)}
        for col in seen:
            votes[col] += 1
    y, r = votes["yellow"], votes["red"]
    best = "yellow" if y > r else "red" if r > y else None
    return best, y, r
