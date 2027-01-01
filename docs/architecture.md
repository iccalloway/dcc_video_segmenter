# Segmentation architecture plan

Status: phases 1 (model and io), 2 (features and detectors for today's signals), 3 (eval command and labels) and 4 (solver) are implemented, and the first signal of phase 6 (overhead slides). The rest of phase 6 and phase 5 (calibration bootstrap) are not.

## Why

`segment.py` and `teams.py` currently do four jobs at once:

1. read video frames;
2. compute signals (motion bands, house occupancy, handle colours);
3. decide what happened (bursts, direction, house clears);
4. reconcile the result into ends and numbered stones (`repair_ends`, `number_end`).

The rules for (4) are written straight into the code that does (3), so every new
signal means editing the reconciliation logic. Research in December 2026 found several
new signals that should feed the numbering, and they don't fit cleanly into the current
structure:

- overhead slides;
- hack push-off;
- hack-side stone colour;
- stones in play;
- waiting stones;
- skip in the house.

The goal is a structure where a new signal is added by writing a feature, a detector and
a scoring term. Nothing else changes.

## Layers

Each layer depends only on the layers above it.

```
 1  io         video, layout, calibration           where things are in the picture
 2  features   per-frame / per-window measurements   numbers, no decisions
 3  detect     features -> evidence                  "what was seen", with confidence
 4  model      Game / End / Throw / Evidence         plain data
 5  infer      evidence -> model                     candidates + constraints + scores
 6  output     csv, clips, review sheet, Drive       unchanged behaviour
 7  eval       detectors and pipeline vs labels      one command per question
```

### 1. io: sources and geometry

- **`GameVideo`**:
  - path, fps and duration;
  - `frame_at(t)` with a small LRU cache;
  - sequential iteration for full passes.
- **`Layout`**:
  - panel rectangles in 1920×1080 reference coordinates (today's `layout.py`);
  - scaled to the actual resolution, so 720p and 1080p work without code changes.
- **`Calibration`**, per sheet, stored as JSON next to the game:
  - hack point in each end camera;
  - house centre and radius in each overhead;
  - stone radius in px;
  - an empty-sheet background median per panel (stored as an image beside the JSON);
  - overhead orientation, so that "away from the hack" is +y in every panel.

  Sheets differ: house paint, logos and the hack position in frame.

  `io/calibration.py` is **pure data**: the schema, load and save, and a content hash.
  It computes nothing. This keeps layer 1 free of dependencies on later layers.

#### Calibration bootstrap

Finding the hack needs slide times, slides need `overhead_flow`, and `overhead_flow`
needs orientation and background from calibration. Computing calibration inside layer 1
would be a cycle. Instead, `calibrate/` (a separate module above `detect/`, run before
the main pipeline) works in two stages:

1. **Layout-only.** Background medians, overhead orientation, house centre and radius,
   and stone radius. These need only frames and the panel layout.
2. **Event-based.** Run `overhead_flow` and the `Slide` detector with stage-1
   calibration, then locate the hack from foreground just before each slide.

**Not needed for slides, as it turned out.** The overheads face the same way on every
sheet, so orientation is a constant (`HACK_AT_TOP` in `io/layout.py`), and the flow needs
no background. `overhead_flow` therefore reads no calibration, and the bootstrap is built
when the first signal that needs a hack or house position is (hack-side `HandleColour`,
`PushOff` or `StonesInPlay`).

Each stage writes its fields to the calibration JSON. A field already set by hand is
never overwritten.

#### Cache key

A feature's cache key is `(name, version, calibration hash of the fields it reads)`. The
hash is also stored in the `.npz` metadata. Hand-editing `calibration.json` therefore
recomputes `hack_box` or `stone_circles`, instead of silently serving stale tracks.
Each feature declares the calibration fields it reads, so editing the hack point doesn't
invalidate `end_motion`.

### 2. features

A **feature** turns video (+ calibration) into an array over time. It makes no
decisions. There are two kinds, so that the runner, not the feature, owns the decode
loop:

```python
class FrameFeature(Protocol):
    """Fed frames by the runner; features at the same rate share one decode pass."""
    name: str; version: int; rate: float           # samples per second
    reads: list[str]                               # calibration fields used (cache key)
    def init(self, calib: Calibration) -> None: ...
    def update(self, t: float, frame: np.ndarray) -> None: ...
    def finalize(self) -> FeatureTrack: ...

class SeekFeature(Protocol):
    """Needs random access or its own timing, e.g. frames around given times."""
    name: str; version: int
    reads: list[str]
    needs: list[str]                               # tracks or evidence it samples around
    def compute(self, video: GameVideo, calib: Calibration, inputs: dict) -> FeatureTrack: ...

@dataclass
class FeatureTrack:
    t: np.ndarray          # (N,) seconds
    values: np.ndarray     # (N, K)
    columns: list[str]
```

**The runner:**
- groups the uncached `FrameFeature`s by rate;
- decodes the video once per rate group, feeding each frame to every feature in the
  group;
- then runs the `SeekFeature`s.

Tracks are cached as `<game>/features/<name>.v<version>.<calibhash>.npz`. This replaces
the ad-hoc `motion.npy` and `occupancy.npy`.

Most features are `FrameFeature`s. The hack-side colour reading samples a few frames
around each push-off, so it is a `SeekFeature`. So is stones-in-play, which only needs
frames between throws.

| Feature | Source | Today |
|---|---|---|
| `end_motion` | end cameras, bottom band | `motion.extract` |
| `house_occupancy` | overheads | `teams.occupancy` |
| `overhead_flow` | delivery-end overhead, 4 zones, Farneback | research |
| `hack_box` | end camera, box at the hack: foreground, motion, downward/sideways flow | research |
| `stone_circles` | overheads: fixed-radius discs with a centred handle colour | research |
| `waiting_area` | end camera beside the hack: handle-colour area per side | research (weak) |

### 3. detect: evidence

A **detector** turns feature tracks into typed evidence. It never assigns ends or
stone numbers.

```python
class Detector(Protocol):
    needs: list[str]                                      # feature names
    def detect(self, feats: dict[str, FeatureTrack], calib: Calibration) -> list[Evidence]: ...

@dataclass
class Evidence:
    t_start: float         # observed interval, seconds
    t_end: float
    t_release: float       # estimated release time at the near hog line
    release_sd: float      # uncertainty of that estimate, seconds
    toward: str            # "scoreboard_end" | "window_end"
    confidence: float      # 0..1
    source: str            # detector name
```

**Release time is the shared reference.** A delivery runs about 20–25 s, from the
push-off at the hack to the stone stopping in the far house. Different detectors see
different parts of it:

- `PushOff` is at the start.
- `Slide` covers the first few seconds.
- `Arrival` is at the end, with a time that depends on the stone's weight.

Each detector therefore maps what it saw to an estimated release time, with an
uncertainty:

- `PushOff` gives the push-off time plus about 1.5 s, with a small uncertainty.
- `Arrival` gives the arrival time minus the typical travel time, with a large
  uncertainty: a guard and a takeout differ by several seconds.

The offsets are fitted per detector by the eval command against labelled throws.
`candidates.py` clusters on `t_release` using `release_sd`, never on raw times. The
observed `t_start`/`t_end` are kept for clips and review.

Evidence kinds are subclasses with their own payload:

| Evidence | Payload | Measured on the 5 local games (Dec 2026) |
|---|---|---|
| `MotionBurst` | strength | current pipeline |
| `Slide` | zones crossed | matched 94–98% of fours throws, 89% of doubles throws; also found 5 real throws the pipeline missed |
| `PushOff` | crouch length, side/down ratio | 62–93% recall alone; Slide or PushOff covers 91–100% |
| `Arrival` | – | current pipeline |
| `HouseClear` | – | current pipeline (end boundaries) |
| `HandleColour` | red/yellow, votes | 89–99% agreement with the current colours; most disagreements are numbering errors in the current output |
| `StonesInPlay` | lower bound, total and per colour | fixed-radius circles + memory: median 1–3 below stones thrown. Over the bound on 0 throws in three games, a few in two (a moved stone counted twice, being fixed) |
| `SkipPresent` | – | present in 41–84% of real throws; useful against practice slides in fours, not in doubles |
| `WaitingStones` | approx. count per colour | too unreliable for numbering; usable only as early/late in an end |

### 4. model

Plain dataclasses with no logic:

```python
@dataclass
class Throw:
    t: float; toward: str
    end: int | None = None; stone: int | None = None
    colour: str | None = None; thrower: str | None = None
    flags: list[str] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)   # what supported it

@dataclass
class End:
    number: int; toward: str; stones: int        # 16 or 10
    throws: list[Throw]

@dataclass
class Game:
    video: GameVideo; kind: str                  # "fours" | "doubles"
    ends: list[End]; other: list[Throw]          # practice slides, walk-pasts
```

`throws.csv` is a view of this model. Its columns stay the same, so the web app and
Drive upload are untouched.

### 5. infer: candidates, constraints, scores

The pipeline infers in three steps.

1. **Candidates.** Cluster all throw-like evidence (`MotionBurst`, `Slide`, `PushOff`,
   `Arrival`) on estimated release time into candidate throws. Each candidate keeps the
   evidence that supports it.
2. **Segmentation into ends.** Find end boundaries from `HouseClear` and direction
   changes, as today. A boundary needs both: a clear house, then delivery direction
   flipping. Known edge cases, which `eval pipeline` reports separately so we can see
   whether they ever split or merge ends:
   - **A mid-end clear.** A double takeout, or a run of takeouts, empties the house with
     no direction change. That isn't a boundary. The direction requirement already
     covers it; the risk is a direction misread at the same time.
   - **An end that starts with no prior clear,** such as the first end or after a gap in
     the video. Direction flips with no `HouseClear`. Allow the boundary, but flag it.
   - **A blanked or conceded end.** Fewer stones than expected, then a clear. The
     `stone_count` penalty prices it rather than forcing stones in.
   - **The first and last ends.** "Practice" means before the first boundary that is
     followed by a sustained run of throws, or after the last complete end. It is never
     simply "before the first `HouseClear`".
3. **Labelling** of each end. Choose which candidates are real throws and assign each a
   stone number and colour, minimising the total cost of the terms below. The search
   space is small (at most 16 stones, about 20 candidates), so a DP over
   (candidate, stones so far, colour so far) is exact. That is today's `number_end` DP,
   generalised.

**Terms** are pluggable. The DP makes one of two moves at each candidate: accept it as
the next stone, or skip it. A term can price either move:

```python
class Term(Protocol):
    name: str
    weight: float
    def accept_cost(self, cand: Candidate, stone: int, colour: str,
                    state: EndState, ev: EvidenceIndex) -> float: ...
    def skip_cost(self, cand: Candidate, state: EndState, ev: EvidenceIndex) -> float: ...
    # most terms return 0 from one of the two
```

**DP state** is `(candidate index, stones accepted, colour of the last stone)`. Every
term below except `thrower_order` depends only on that state and the current candidate.

**There are three tiers of terms.** All costs are finite, so one DP pass always finds a
labelling.

| Tier | Weight | Meaning |
|---|---|---|
| structural | effectively infinite (1e6) | the rules of the game, which can't be broken |
| physical bound | ~10× a soft term | a measured count that is usually right but can be miscounted |
| soft | 1× | evidence that leans one way |

| Term | Tier | Rule |
|---|---|---|
| `alternation` | structural | colours alternate (in doubles, the placed stones set who throws first) |
| `remaining_bound` | structural | stone number ≤ the throws still possible in the end |
| `stone_count` | physical | an end has 16 (fours) or 10 (doubles) throws. Short ends happen (a conceded end, a missed throw), so this is a penalty per missing stone, not a rule |
| `in_play_bound` | physical | penalty per stone that the stones-in-play count, per colour, exceeds the stones thrown so far |
| `colour_reading` | soft | cost when a `HandleColour` disagrees, scaled by its confidence |
| `throw_support` | soft | `accept_cost` for a candidate with weak evidence; `skip_cost` for skipping a strong one (today's `SKIP_COST`) |
| `practice` | soft | candidates outside the game's ends with no `SkipPresent` cost more to accept |
| `thrower_order` | soft, after the DP | see below |

A miscounted stone therefore never makes an end unsolvable: the bound is simply
outweighed by the other evidence.

**Flags come from term costs.** Each solved throw records which terms cost it anything
and how much. Any non-zero cost from a physical-bound term, or a soft cost above a
threshold, becomes the `check`/`flag` text in the CSV, for example "colour reading
disagrees" or "4 stones in play before stone 3". This replaces today's hand-written
`label_checks`.

**`thrower_order` doesn't fit the DP state.** Checking that stones 1 and 3 have the same
thrower needs to know which candidate became stone *k−2*, and that isn't in
`(candidate, stones, colour)`. Adding it would multiply the state by the number of
candidates. Instead:

- the DP returns its top-K labellings per end (K ≈ 10, a standard k-best DP);
- a rerank step adds `thrower_order` and any other non-Markov terms;
- the best total wins.

Non-Markov terms get a separate interface (`PathTerm.cost(labelling, ev)`). This isn't
needed until thrower identification exists. Phase 4 only has to keep the DP's output
as a list of labellings, so the rerank step can slot in later.

**As built in phase 4** (`infer/`), with these differences from the design above:

- **State.** The DP keeps the last accepted candidate, not only the count. That lets it
  enforce the 30 s minimum between throws, which used to be a greedy first-come rule that
  could drop a real throw after a walk-past.
- **Support comes from the stone.** `throw_support` rests mainly on how many frames show
  the delivered stone: 147 of 149 detected throws on the labelled games had some, and none
  of the 5 other free-standing candidates did. The colour reading is therefore taken for
  every candidate, not only for accepted throws.
- **`stone_count` is soft** (0.6 per stone, 0.5 after the last throw seen), not 10×. At
  10× the solver would accept a walk-past to fill a gap left by an undetected throw.
- **Built in, not terms:** alternation, the remaining bound and the minimum gap. The
  search only visits labellings that obey them. The doubles placed stones are a cost on
  the first colour.
- **Not built yet:** `in_play_bound`, `practice` and `thrower_order` wait for their
  signals (phase 6). The solver returns its top K, ready for the rerank.
- **Known weakness:** a stone arriving from the far end can be taken for a delivery, as the
  colour reader doesn't check which way it moves. Seen once in the seven local games; a
  clearer real throw now outweighs it.

**End boundaries.** A `HouseClear` can come too early, when a stone is moved or hidden while
the end is still being played. `infer/ends.py` compares the slides on both sides: if they
keep going the old way until the house next empties, the boundary moves there. On the seven
local games this moved two of the switches between directions, both checked on video.

### 6. output

`export_clips`, `review_sheet`, `write_csv` and `upload` move here unchanged. They read
the model, not the internal throw dicts.

### 7. eval

`scripts/evaluate.py` becomes a package command:

```
dcc-segmenter eval detectors  [--detector slide] [--games games/]
dcc-segmenter eval pipeline   [--labels labels/]
```

- **Labels.** Hand-checked `throws.csv` files kept under `labels/<game>.csv`. These are
  small and can be committed. Until enough exist, the current pipeline output serves as
  weak labels.
- **Detector report.** Match rate within a time window, extras, and what the extras
  are: before or after the game, or in mid-game.
- **Pipeline report.** Per-end counts and number/colour agreement with labels, plus a
  list of disagreements with timestamps for review.
- **Regression gate.** A fixed set of games and scores, kept in `labels/baseline.json`,
  and a test that fails if the pipeline gets worse.

## Registry and game kinds

Which features, detectors and terms run is configuration, not code:

```python
PIPELINES = {
    "fours":   Pipeline(features=[...], detectors=[...], terms=[..., "practice", "skip_present"]),
    "doubles": Pipeline(features=[...], detectors=[...], terms=[...], stones_per_end=10),
}
```

The game kind already comes from the config (`stones_per_end`). New kinds, such as a
practice session or a league with eight ends, become new entries.

## Package layout

```
src/dcc_segmenter/
  io/         video.py  layout.py  calibration.py      # calibration: schema + load/save only
  calibrate/  layout_stage.py  hack_stage.py           # bootstrap; may use features/ and detect/
  features/   base.py  motion.py  occupancy.py  overhead_flow.py  hack.py  stones.py
  detect/     base.py  bursts.py  slides.py  pushoff.py  colour.py  inplay.py  house_clear.py
  model.py
  infer/      candidates.py  ends.py  terms.py  solver.py
  output/     csv.py  clips.py  review.py
  eval/       detectors.py  pipeline.py  labels.py
  pipeline.py           # wiring: registry -> features -> detectors -> infer -> output
  cli.py  config.py  replays.py  live.py  scheduler.py  upload.py  web/   (unchanged)
```

Where today's code goes:

| Today | Moves to |
|---|---|
| `layout.py` | `io/layout.py` |
| `motion.frames`, `motion.extract` | `io/video.py`, `features/motion.py` |
| `segment.smooth`, `bursts` | `detect/bursts.py` |
| `segment.direction_track`, `direction_segments`, `local_lag` | `infer/ends.py` (direction), with the burst detector |
| `segment.occ_segments` | `detect/house_clear.py` |
| `segment.detect`, `repair_ends` | `infer/candidates.py`, `infer/ends.py` |
| `teams.occupancy`, `yellow_count`, `yellow_blobs_y` | `features/occupancy.py` |
| `handle.candidates`, `throw_colour` | `detect/colour.py` (delivery-end camera reading, kept as a second `HandleColour` source) |
| `teams.number_end`, `_weight` | `infer/solver.py` + `infer/terms.py` |
| `teams.doubles_first`, `doubles_start` | `detect/colour.py` + the `alternation` term for doubles |
| `teams.assign_teams` | `infer/solver.py` |
| `segment.label_checks` | flags derived from term costs in the solver |
| `segment.export_clips`, `review_sheet`, `pipeline.write_csv`, `summary` | `output/` |
| `scripts/evaluate.py` | `eval/` |

## Migration

Each phase is one PR, and each must leave `throws.csv` identical on the local games
unless the phase says otherwise.

1. **Model and io.**
   - Add `model.py`, `io/video.py`, `io/layout.py`, and resolution-independent cropping.
   - The pipeline converts its throw dicts to the model at the end.
   - *Check:* identical CSVs.
2. **Features and detectors for what exists today.**
   - Wrap `motion`, `occupancy` and the handle-colour reading as features and detectors
     behind the new interfaces, with the runner and the feature cache.
   - Keep `segment.detect` and `assign_teams` calling them.
   - *Check:* identical CSVs; the cache works and is invalidated by a calibration edit.
3. **Eval command and labels.**
   - Move `scripts/evaluate.py` into `eval/` and add detector and pipeline reports.
   - Hand-check labels for at least two games: one fours, one doubles.
   - *Check:* a baseline is recorded.
   - This comes before the solver rewrite, so that the rewrite is checked against
     ground truth, not just against the old output.
4. **Solver.**
   - Reimplement `repair_ends` + `number_end` as candidates + solver, with the current
     rules as terms (`stone_count`, `alternation`, `throw_support`, `colour_reading`).
   - The DP returns top-K labellings, even though only the best is used for now.
   - *Check:* no worse than the baseline on the labelled games. Every CSV difference
     from the old output is listed, and each is either an improvement against labels or
     reviewed.
5. **Calibration bootstrap.**
   - The two-stage `calibrate/` pass, with JSON written per sheet.
6. **New signals, one PR each,** each judged by the eval command against the baseline.
   1. `Slide` into candidates (fixes missed throws). *Done.* A slide joins the motion
      burst it belongs to (starting 7 s before to 2 s after it) or becomes a candidate of
      its own. A `slide` term makes a throw without one cost 1.0: it was the only
      sign that stones being cleared off the ice weren't a throw. `PushOff` is left out: with slides, no throw is missed on the labelled
      games. It can be added if a new game shows misses.
   2. Hack-side `HandleColour` as the main colour source.
   3. `StonesInPlay` → `in_play_bound`.
   4. `SkipPresent` → `practice`.
   5. Thrower re-identification → `thrower_order` (needs its own research first).

Phases 1–2 change no behaviour. Phase 4 may change output, but only in ways the labels
from phase 3 can judge. Phase 6 is where accuracy improves.

When a change improves the results, raise `METHOD` in `pipeline.py`. Each sheet's
`analysis.json` records the method that made it, and the web app offers to re-run the ones
made with an older method.

### Manual corrections

`detected.csv` is what the pipeline found; `throws.csv` is the result, with the labels file
applied (`corrections.py`). Accuracy is measured on `detected.csv`, so correcting a game
can't make the detection look better. After a new detection, `corrections.merge` compares
the labels file with the old detection to tell which rows a person touched, and replaces
only the others.

### Shots (proof of concept)

`shots.py` stands apart from the pipeline: it reads `throws.csv` and the clips, and writes only
to `<sheet>/shots/`. It compares the target house's overhead with a picture of the same sheet
without stones, made from throws going the other way and from the moments before each end's first
throw. Nothing is in play before an end's first throw. More stones than have been thrown are kept but
reported, since that usually means the throw list misses one. Discs that differ and stay put are
candidates, and a small logistic regression separates stones from people standing still. Its
training labels come from the clips themselves: a disc seen both after one throw and before the
next is a stone. For the same reason each state is read from both clips around it.

A stone can't vanish before the next throw arrives, so a spot where the empty sheet shows a moment
later was a person. A stone on the hog line is out unless it hit
another stone. Players take a hogged one off, so one still there at the next throw is in play; after an
end's last throw, it's in play if another stone moved. A player may push a hogged stone off along
the side: one that turns with nothing to hit, without slowing down, is that, not the throw.

The overhead ends just behind the back line, so a stone biting it from behind is partly cut off,
sometimes with its whole handle. Those are found separately: a disc that explains the change at the
picture's edge, in the same place after one throw and before the next, or perfectly clear in one while
someone stands over it in the other. If the handle can't be seen, the colour is that of the stone last
seen going there.

`shot_paths.py` follows stones that went out, at ten frames a second: discs that look like a stone
(a coloured handle in granite, or on paint just a stone-sized change from the empty sheet) are
linked into tracks. Away from other stones a track has to carry on straight. Only
positions where a stone was seen are kept, every half second, without the ones too far off a smooth
curve to be the stone. Collisions are worked out from the thrown stone on: whichever moving stone was
within reach of another when that one started to move hit it, at the moment they touched. If the thrown
stone wasn't seen coming, it must have hit the first one that moved, on the side opposite to where that
one went. A stone that comes within touching distance of one that stays put, while it's in view, grazes it: that
also counts as a hit, since such a push is often too small to measure. Stones of one
colour that moved are told apart by where their tracks lead; which places are nearest only decides when
they couldn't be followed.
Players often stop a stone that's sliding through before the back line. It counts as burned if, behind
the tee line, something reaching out from it (a broom, a foot) stays with it for four frames and it slows
down sharply or turns there for good, or if it slides under a player and doesn't come out where it should.
A skip who sweeps a stone out stays beside it too, but it carries on as before. A touch that changes
nothing can't be told from that.

Someone in red can look like a moving stone. Tracks where the red reaches well past the size of a stone
are dropped.

A stone can also come to rest out of play but still in the picture: at the hog line without having
cleared it, or just behind the back line. `lying_out` looks for one there with the method for cut-off
stones, since the picture ends close to both lines. It isn't used at the side lines: the picture ends
before them, or so close that a stone past one can't be made out. For the others, which line a stone
went out over comes from where it was last seen and its direction.

`shots.protected` checks the free guard zone rule for the stones a throw took out. It's applied when
results are sent, not stored with them, so changing a game's rule (`<sheet>/shots/rule.json`) needs no new
analysis. It goes by the stone number in the throw list, so a missed throw shifts it. A guard within 0.15 ft
of touching the house is marked as too close to tell. Only the throw itself counts: whether players
put the stones back isn't looked at.

Positions are in feet from the button, in the throw's result as well as in the tracks.

## Decisions

- **Live recordings: end-level batching.** There is no true incremental detection.
  Features accumulate as the video arrives. After each end boundary (a `HouseClear`
  followed by a direction flip), detectors and the solver run on that end. The DP needs
  a whole end anyway, and this reuses the batch pipeline unchanged.
- **Resolution: stay at 720p for now.** Once the eval command exists, run
  `stone_circles` and `HandleColour` on one or two games at both 720p and 1080p.
  Switch only if the accuracy gain justifies the extra storage and download time.
  Resolution-independent cropping (phase 1) makes the comparison a config change.
- **Labelling: in the web app.** Built in phase 3 as the **Label** tab (now **Manual corrections**)
  (`web/label_api.py`, `frontend/src/views/LabelView.tsx`): the full game video next
  to an editable list of throws. Saving writes `labels/<game>__<sheet>.csv` and
  leaves the pipeline's `throws.csv` alone.

## Known edge cases to track

| Case | Where it bites | Reported by |
|---|---|---|
| Mid-end house clear | end splitting | `eval pipeline`: ends with ≠ expected stones, next to a `HouseClear` |
| End with no prior clear | end merging, practice detection | same |
| Stone nudged a short distance | `StonesInPlay` counts it twice | `eval detectors --detector inplay`: in-play count above stones thrown |
| Red stones on red paint, stones under people | `StonesInPlay` undercounts | gap between count and stones thrown (harmless for a lower bound) |
| Practice slides with a skip in the house | `practice` term | extras before the first end |
