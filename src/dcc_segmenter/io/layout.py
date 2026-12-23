"""Panel layout of the Detroit Curling Club multi-view stream.

Coordinates are fractions of frame width/height, measured from a 1920x1080
frame (white 6px borders between panels), so they work at any resolution.

  +-----------------+---------+-----------------+
  |  END VIEW A     | OVER A  |  END VIEW B     |
  |  looks at the   | (blue)  |  looks at the   |
  |  blue house     +---------+  red house      |
  |                 | OVER B  |                 |
  |                 | (red)   |                 |
  +-----------------+---------+-----------------+
"""

W, H = 1920, 1080

PANELS_PX = {
    "end_blue": (0, 0, 836, 1080),       # x0, y0, x1, y1
    "over_blue": (842, 5, 1129, 538),
    "over_red": (842, 544, 1129, 1077),
    "end_red": (1135, 0, 1920, 1080),
}

PANELS = {k: (x0 / W, y0 / H, x1 / W, y1 / H) for k, (x0, y0, x1, y1) in PANELS_PX.items()}


def crop(frame, name):
    h, w = frame.shape[:2]
    fx0, fy0, fx1, fy1 = PANELS[name]
    return frame[round(fy0 * h):round(fy1 * h), round(fx0 * w):round(fx1 * w)]


def panel_box(name, shape):
    """(x0, y0, x1, y1) in pixels of panel `name` in a frame of `shape`."""
    h, w = shape[:2]
    fx0, fy0, fx1, fy1 = PANELS[name]
    return round(fx0 * w), round(fy0 * h), round(fx1 * w), round(fy1 * h)


# Directions of play, named for what is behind each house (house colours
# differ between sheets).
DIRECTIONS = ("to_scoreboard_end", "to_window_end")

# Overhead of the house a throw is played to.
TARGET_HOUSE = {"to_scoreboard_end": "over_blue", "to_window_end": "over_red"}

# End camera that sees the delivery: it stands behind the target house and
# looks back down the sheet at the hack the thrower pushes off from.
DELIVERY_CAMERA = {"to_scoreboard_end": "end_red", "to_window_end": "end_blue"}

# Overhead of the house a throw is delivered from (the thrower slides through it).
DELIVERY_HOUSE = {"to_scoreboard_end": "over_red", "to_window_end": "over_blue"}

# Each overhead shows its house at the outer edge of the stream: over_blue's at
# the top, over_red's at the bottom. The same on every sheet.
HACK_AT_TOP = {"over_blue": True, "over_red": False}
