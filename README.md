# Curling throw segmentation

Splits a Detroit Curling Club sheet stream into individual throws, each
labelled by end, stone number and team colour, and cuts one video clip per
throw. Uses only the fixed camera panels (motion + stone colour); no ML.

## Output

For each game: `games/<date>_<time>_<name>/sheet<N>/`
- `clips/E03_S07_yellow.mp4`: one clip per throw, from ~5 s before the delivery
  until the stone settles (max 40 s, or until the next delivery).
- `throws.csv`: end, stone, team, time in the video, direction, clip name, and
  a `check` column for ends whose labels need a look (see below).
- `review.jpg`: per throw, the delivery frame and the target house afterwards.
- `game.mp4` (the full game cut), `motion.npy`, `source.json`.

`direction` is `to_scoreboard_end` (the house in the left panel, scoreboard
behind it) or `to_window_end` (right panel, clubhouse windows behind it).
House colours differ per sheet, so they aren't used as names.

## Scheduled processing (from YouTube replays)

The club streams each sheet for a whole session (several draws) and keeps the
replay public afterwards, so games are fetched **after** they're played and
the Mac doesn't need to be on during the game.

1. List your games in `schedule.toml` (see `schedule.example.toml`): one
   `[[draw]]` per game with start time and sheet, or a weekly `[[league]]`.
   `stones_per_end = 10` for doubles. Edits apply on the next hourly run.
2. `.venv/bin/python install_schedule.py` (once) installs a launchd job that
   runs `process_pending.py` every hour (`--list`, `--uninstall`).

For each game whose draw window has ended, `process_pending.py` finds that
sheet's replay, downloads only the game (from 15 min before the draw time,
since games often start early, `preroll_min`), then segments it, assigns
teams and cuts clips. Games retry hourly until done; after 21 days they're
marked `GAVE_UP`. Log: `games/logs/replays.log`. `--dry-run` shows what's
pending. Disk: ~0.7 GB per game video plus ~0.6 GB of clips.

Manual: `.venv/bin/python segment.py VIDEO OUT_DIR` (or `MOTION.npy OUT_DIR
--video VIDEO`), `--no-clips` to skip clips. `capture_game.py` still records a
live stream by hand if replays ever disappear.

## How it works

- `extract_motion.py`: decodes at 5 fps via ffmpeg (~1 min per hour of video);
  records changed-pixel fractions per panel band.
- `segment.py`:
  - **Direction of play**: the two end cameras face each other. For a throw,
    the delivery-end camera's near zone fires first and the other's ~5–9 s
    later. A 90 s sliding cross-correlation gives the direction over time;
    flips under 3 min are merged away (shortest first).
  - **Throws**: a near-camera burst followed 3–16 s later by a far-camera
    burst, at least 30 s after the previous throw, and with motion reaching
    the target house's overhead 8–30 s later (rejects players walking back up
    the sheet).
  - **Ends from the stones**: when the video is available, `teams.occupancy`
    counts yellow stones in each house every 5 s (static paint masked out).
    An end closes when its house is cleared, so each interval between clears
    is one end, played toward the house cleared at its close. Where that
    signal is missing (before the game, after it), the motion direction is
    used.
  - **Throws** also count with no far-camera burst when the target house
    clearly reacts (doubles: fewer sweepers, the skip stands in the house).
  - **Ends + repair**: a direction change starts a new end. Then each end is
    repaired using the fixed stone count: weak extras (no house arrival and a
    short-window direction that disagrees) are dropped; doubtful throws at a
    boundary move to the neighbouring end when one end is short and the other
    long; any remaining excess drops the least convincing throws. Groups of
    fewer than half an end (practice, post-game, next draw warming up) are
    flagged `suspect` and get no clips.
- `teams.py`: counts yellow handles in the target house before and after each
  throw (yellow is visible on every sheet; red isn't on Sheet 2's red houses).
  One majority vote per end decides which colour threw the odd stones.
  Doubles (`stones_per_end = 10`): the pre-placed stones decide instead (the
  team whose stone is the guard throws first). If a yellow stone lands
  before the end's first detected throw, that end is numbered from 2.
- `evaluate.py`: per-end counts on the recorded test games.

## Accuracy (4 recordings: 15 fours ends, 6 doubles ends)

- Ends and directions: all correct (`evaluate.py`).
- Fours: every completed end has 16 throws.
- Doubles (one game, Sheet 4): 56 of 60 throws found (ends 10, 9, 10, 9, 10,
  8); two of the misses are an end's first stone, which is detected and
  numbered around. The last end ran short of time or lost two throws.
- Team colour: correct in every end checkable against the scoreboard (the
  team that scores throws first next end): 5/5 fours, 5/5 doubles. End 1 of
  a game can't be checked this way.
- The `check` column marks ends with a missed throw (stone numbers after the
  miss may be one off, and so the team) or a weak colour vote. Look at
  `review.jpg` for those ends.

## Known limits

- Tuned on two sheets and one night; other sheets/lighting may need tweaks.
- Assumes all throws in an end go one way and a known stones-per-end
  (`--stones-per-end`, 10 for doubles; doubles tested on one game).
- End detection from stones needs yellow stones in the house at the end of
  an end; an end where only red stones remain falls back to motion.
- Thrown stones that leave no trace (thrown through the house, hogged) give
  weak colour evidence; the per-end vote absorbs a few of those.
- Clip starts snap to the video's keyframes (every 5 s), so a clip can start
  up to 5 s earlier than planned.
