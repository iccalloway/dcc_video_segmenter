# Labels

Hand-checked throws for a few sheets: the ground truth that
`dcc-segment eval` measures the pipeline and its detectors against.

One file per sheet, named after the folder the pipeline writes for it:
`games/<game>/<sheet>/` -> `labels/<game>__<sheet>.csv`.

| column | meaning |
|---|---|
| `end`, `stone` | end number from 1, stone number in the end (1–16 fours, 1–10 doubles). Blank for practice rows |
| `colour` | `red` or `yellow` |
| `time_s`, `timestamp` | delivery time in `game.mp4` (seconds, and m:ss), as in `throws.csv` |
| `direction` | `to_scoreboard_end` or `to_window_end` |
| `kind` | `throw` (a throw of the game) or `practice` (anything else: a warm-up slide, a slide that isn't a delivery, someone walking past) |
| `checked` | `yes` once a person has confirmed the row, else `no` |
| `note` | free text: why the row needed a look, what was decided |

`scores.csv` has the score of each end as the club's scoreboard showed it: `Y2` is two for
yellow, `-` a blank end. The last end is often not put up. `dcc-segment eval scores` compares
what the pipeline reads with it.

## Checking a draft

Drafts start from the pipeline's `throws.csv` and are corrected with
independent signals (overhead slides, the colour seen at the hack, stones in
play). Rows where those agree say `all sources agree`; the rest say what
disagreed. To check one:

1. Run `dcc-segment web`, open the **Manual corrections** tab and pick the game.
2. Go through the **Doubtful** rows. Fix what's wrong and press `Enter` when a
   row is right. A row that isn't a delivery becomes "Not a throw" (`practice`).
3. Switch to **Unchecked** and confirm the rest, row by row or with
   **Check all** for an end you've looked over.

Changes save to the CSV as you go. The files can also be edited by hand, but
not while the same game is open in the tab: it will refuse to save over them.

A game with no file here starts from its `throws.csv`; the file is created at
the first change. `dcc-segment eval` then includes that game, and reports how
many of its rows are still unchecked.

Matching is by direction and time (within 6 s), so `time_s` only needs to be
roughly right for added rows.

## Baseline

`dcc-segment eval pipeline --save-baseline` records the current scores in
`baseline.json`; afterwards `dcc-segment eval pipeline` fails if any score
gets worse. Save a new baseline only when a change is meant to improve
things and the report shows it did.
