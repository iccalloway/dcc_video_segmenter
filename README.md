# dcc-segmenter

Turns a Detroit Curling Club sheet stream into **one video clip per thrown
stone**, named by end, stone number and team colour:

```
games/2026-12-03_1900_Thursday-Competitive/sheet2/clips/
    E01_S01_yellow.mp4   E01_S02_red.mp4   ...   E06_S16_red.mp4
```

Pick a game in the web app (or list your games in a config file). The tool
downloads it from the club's YouTube replays after it's over, finds every
throw and cuts the clips, which you can watch in the browser or download.
Your computer doesn't need to be on during the game, and no machine learning
or GPU is involved.

## Install

You need Python 3.11+ and [ffmpeg](https://ffmpeg.org/). On macOS with
[Homebrew](https://brew.sh):

```bash
brew install python ffmpeg
```

Then, from this folder:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[web]"      # or `pip install -e .` for the command line only
dcc-segment doctor
```

`doctor` should print `ok`. In a new terminal, run `source .venv/bin/activate`
again before using `dcc-segment` (or call `.venv/bin/dcc-segment` directly).

## Web app

```bash
dcc-segment web
```

This opens <http://127.0.0.1:8765> in your browser. The app runs only on your
computer.

- **Streams** shows every recent sheet stream on the club's channel as a
  timeline per day. Click a sheet's bar at roughly the time your game started
  to fill in the form, choose fours or doubles, and press **Process Game**.
  Opening the page updates the list if it's more than 15 minutes old.
  The draws of known leagues are marked in blue on the bars, with the league's name and draw time: click one and the form is filled in
  with its time, sheet, name, format and rules, ready to process. **Leagues** is where you set each
  league's day, draw times, format, free guard zone rule and, if they aren't the usual ones, the
  game length and how early the video starts. Unless a length is set, a game is cut off when the
  next draw starts. The app comes with the club's 2026–27 leagues, and your changes are kept in `games/leagues.json`.
  Games already processed are in green: click one to open it.
- **Activity**, in the bottom right corner of every page, shows what the app is doing, with a tab each for streams being
  processed, throws being analyzed and clips being downloaded. Shrunk, it shows how far they are. Anything there can
  be cancelled, by anyone who can open the app. Streams are processed one at a time; cancelling one removes what
  it had downloaded and leaves earlier results as they were, but it can't be cancelled while its results are being written.
  **Clear Completed** takes what has ended off your own list. Cancelled analyses finish the throw they're at. The list, and what's waiting in it, is lost when the app restarts.
- **Games** lists processed games and how far each one's manual corrections are. Open one to see each end's throws in the teams' colours, with the
  team that has the hammer on the right and the other on the left, and to:
  - watch the game from any throw on. The timeline under the video shows each one from the start of the delivery until the
    stones lie still (25 s if it isn't analyzed), in minutes since the game's first throw; click anywhere on it to play from there. With
    **Auto-Stop** on, the video stops when the chosen throw is over, and choosing an end cues up just that end; press play to go on with the next. Without the full game video, each throw's clip plays instead;
  - see the score of each end on the scoreboard beside the video, and choose an end there to list its throws below it.
    An end's number has the colour of the team with the hammer. The scores are read from the club's
    scoreboard in the video, which takes a few seconds the first time. The last end often isn't put up
    there: then its score is estimated from where the stones lie, and has a question mark;
  - step through throws with ← / →;
  - download one clip (the arrow at the end of its row), or all clips of an end or the game plus `throws.csv` as a zip;
  - **re-run** the detection on the video already downloaded. This replaces
    the clips and `throws.csv` (and the uploaded copy, if `upload` is set).
    Your manual corrections are kept. This, the YouTube link and the review sheet
    (one picture of every throw's delivery and result, to download) are under **More info**.

  **Throw analysis** (experimental), beside the video, shows the stones in play before and after
  the chosen throw. Press **Analyze Throw**, **Analyze End Throws** under the list, or **Analyze Game Throws**
  at the top for the whole game (a few seconds per throw, also after you leave the page. What's done is
  kept, and pressing it again carries on with the rest). Once a whole end or game is done, its button becomes
  **Re-Analyze**, for example after the analysis has been improved. The list then shows, for each throw, the zone it
  stopped in (or how it went out), and how many other stones moved and went out. The **Throw Analysis** switch
  under the video hides the drawing. Point at **Legend**, or click it to keep it open, for what the marks mean.

  **Before** and **After** switch the same drawing, so you can
  flip between them. The star is the thrown stone. Faded stones show where the ones that
  moved were seen on their way, about every 1.5 seconds, and more clearly where they hit
  another, with a mark where the two touched. A dotted rim shows where a moved stone lay
  before. Arrows lead from each place to the next: solid for the thrown stone, dotted for
  the others. The thrown stone's first one starts below the hog line, where it came from,
  and a note says when the stone wasn't seen on its way. A gray X marks where a
  stone went out of play. If it went out of the picture, the X is in a ring where it left,
  pointing the way it went. An orange-red X marks where a stone last was
  before a player touched it while it was still sliding. The list says how the thrown stone ended: the zone
  it stopped in, hogged, past the back line, over the side line or burned. Zones 1 to 3 run from
  the hog line to the house and 4 to 10 from the front of the house to the back line, with 7 level
  with the button; they're numbered down the side of the drawing. They say how far a stone came,
  not how wide. A note under the video says when something needs
  a look, such as a stone that isn't the colour in the throw list.
  A shield instead of an X marks a stone that the throw wasn't allowed to take out yet. Pick
  the game's **Free guard zone** rule under **More info**: four rock (the other team's guards are
  protected through stone 4), five rock (through stone 5), doubles (every stone, through
  stone 3) or no check. Games follow their league's rule (**Leagues** on
  the Streams page) until you pick one. Without a league it's four rock, or doubles for doubles games. After
  always shows how the throw left the stones, not where players put them back.

  When the detection has improved since a game was processed, the game is
  marked **Older detection**, and one button re-runs all of those.
- **Manual corrections**, in the last column of the games list, is for checking and correcting
  a game's throws by hand, listed on the left. Selecting a row plays the full game video from 5 seconds before that throw.
  - Correct the end, stone, colour, direction or time, mark a row as not a
    throw, delete it, or add a missed throw at the video's current time.
  - Setting an end, stone or colour on a "Not a throw" row makes it a throw.
    **Number the rest of the end** renumbers the throws after it.
  - **Doubtful** lists only the unchecked rows with a note saying what's in
    question. Each end has a renumber button and a **Check all** button.
  - Each control shows its keyboard shortcut; `Enter` confirms a row and
    goes to the next, and `←` / `→` step through the rows.
  - Changes save automatically to `labels/` (change it with `--labels` or the
    `labels_dir` setting). A few seconds after your last change they're
    applied to the game: its throw list, clips, review sheet and downloads.
    A clip is only cut again if its stretch of video changed.
  - A re-run keeps every row you checked, changed or added, and doesn't bring
    back rows you deleted. Rows you never touched take the new detection. A
    game with every row checked isn't changed.
  - With `upload` set, a corrected game is uploaded again on the next
    `dcc-segment run` or `upload`.

The web app and the commands below share the same `games/` folder, so games
processed either way show up in both. To read settings such as `output_dir`
from a config, use `dcc-segment web --config config/my_games.toml`.

## Docker

Instead of installing Python and ffmpeg, you can run the tool in
[Docker](https://docs.docker.com/get-docker/) (Docker Desktop on macOS or
Windows). From this folder:

```bash
docker compose up -d --build
```

This builds the image and starts the web app at <http://localhost:8765>.
Results go to `games/` in this folder, just as with a local install.

To also process the games in a config every hour (the Docker equivalent of
`dcc-segment schedule install`), put the config at `config/schedule.toml` and
start the `schedule` profile:

```bash
docker compose --profile schedule up -d
```

- **Logs:** `docker compose logs -f`. **Stop:** `docker compose down`.
- **Settings**, as environment variables or in a `.env` file next to
  `docker-compose.yml`:
  - `DCC_CONFIG`: the config file in `config/` that the scheduler runs and
    the web app reads its settings from (default `schedule.toml`).
  - `DCC_PORT`: the web app's port (default 8765).
  - `DCC_TZ`: the club's time zone, used to read draw times (default
    `America/Detroit`).
  - `DCC_UID`, `DCC_GID`: who owns `games/` if Docker has to create it
    (default 1000).
- **Other machines:** the web app only accepts connections from the computer
  running it. It has no login and can start downloads, so only open it to a
  network you trust, by changing the `ports` line in `docker-compose.yml` to
  `"8765:8765"`.
- **Updating:** YouTube changes often break downloads until yt-dlp catches up.
  Rebuild to get the latest yt-dlp:

  ```bash
  docker compose build --pull --no-cache && docker compose up -d
  ```

- **File ownership:** results are written as the user who owns `games/`. If
  `games/` doesn't exist yet, it's created for user and group 1000; set
  `DCC_UID` and `DCC_GID` (your `id -u` and `id -g`) to use another.
- **Other commands** run in the image, for example a dry run:

  ```bash
  docker compose run --rm web run /data/config/schedule.toml --dry-run
  ```

### Google Drive in Docker

The image includes rclone. Its sign-in lives in `rclone/rclone.conf` in this
folder (git-ignored; anyone with that file can reach the Drive account, so
don't share it). Set it up once, either way:

- **On the Docker machine:** run rclone's setup in the container. Name the
  remote `gdrive`, choose Google Drive, and answer **n** to "Use web browser
  to automatically authenticate?". rclone then prints a `rclone authorize`
  command to run on any computer with a browser and rclone installed; paste
  the token it gives back into the prompt.

  ```bash
  docker compose run --rm web rclone config
  ```

- **Or copy an existing setup:** if you've already run `rclone config` on
  another computer, copy its config file (`rclone config file` shows where it
  is) to `rclone/rclone.conf` here.

Then add `upload = "gdrive:DCC Clips"` to `[settings]` in your
`config/schedule.toml` and restart (`docker compose --profile schedule up -d`).
Both the scheduler and the web app read that file, so games from either are
uploaded. To check the connection, or to upload games already processed:

```bash
docker compose run --rm web rclone lsd gdrive:
```

```bash
docker compose run --rm web upload /data/config/schedule.toml
```

### Behind a reverse proxy

The app uses relative URLs, so it works at a site's root or under a path.
For example, with Caddy at `example.com/dcc_streams/`:

```caddyfile
example.com {
    redir /dcc_streams /dcc_streams/
    handle_path /dcc_streams/* {
        basic_auth {
            # caddy hash-password
            club $2a$14$...
        }
        reverse_proxy localhost:8765
    }
}
```

If pages start to load and then hang on some networks, HTTP/3 may be getting lost on the
way: it uses UDP, which not every network handles well. Turn it off at the top of the Caddyfile:

```caddyfile
{
    servers {
        protocols h1 h2
    }
}
```

Keep the login: the app has none of its own, and anyone who can open it can
start downloads and fill the disk.

## Command line

1. Copy an example config and list your games:

   ```bash
   cp config/example.toml config/my_games.toml
   ```

   ```toml
   [[draw]]
   name = "Thursday Competitive 2026-12-03"
   start = "2026-12-03T19:00"     # draw start, local time
   sheet = 2
   ```

2. Process games that have already been played:

   ```bash
   dcc-segment run config/my_games.toml --dry-run   # shows which replay each game uses
   dcc-segment run config/my_games.toml
   ```

   It takes about 5–10 minutes per game, mostly downloading.

3. Optionally, have upcoming games processed automatically every hour:

   ```bash
   dcc-segment schedule install config/my_games.toml
   ```

   The hourly job re-reads the config each time, so add games whenever you
   like with no reinstall. Results land in `games/` under the folder you ran
   the install from, and the log is `games/logs/replays.log`.

## Google Drive

Processed games can be copied to Google Drive (or Dropbox, OneDrive, S3 and
[many others](https://rclone.org/overview/)) with [rclone](https://rclone.org),
so the league can watch clips without running the tool.

1. Install rclone and connect it to Google Drive once. Name the remote
   `gdrive` when it asks; it opens a browser to sign in to the Google account
   the clips should go to (a club account is best if the clips are for the
   whole league).

   ```bash
   brew install rclone
   rclone config
   ```

   The sign-in is stored in rclone's own config on your computer, not in this
   project. When rclone asks for a scope, `drive.file` limits it to the files
   it creates rather than your whole Drive (let rclone create the `DCC Clips`
   folder; with this scope it can't see one you make by hand). (Using Docker? See
   [Google Drive in Docker](#google-drive-in-docker).)

2. Add the destination to your config's `[settings]`:

   ```toml
   [settings]
   upload = "gdrive:DCC Clips"
   ```

From then on, every game is uploaded as soon as it's processed, to
`DCC Clips/<game>/sheet<N>/` in that Drive: the clips, `throws.csv` and
`review.jpg`. The full game video isn't uploaded, since it's large (set
`upload_video = true` to include it, or see [Video store](#video-store):
YouTube only has the replays for a few weeks). Games already processed
are uploaded on the next run, and failed uploads are retried every run. To
upload right away:

```bash
dcc-segment upload config/my_games.toml --dry-run   # show what would be uploaded
dcc-segment upload config/my_games.toml
```

A re-analysed game replaces its files in Drive. Local copies are kept. The web
app shows "Saved to …" on uploaded games, and uploads games it processes if
you start it with `dcc-segment web --config config/my_games.toml`.

Sharing the Drive folder with the league is up to you, in Google Drive.

## Video store

The club's replays stay on YouTube for only two or three weeks, so the full
game videos (about 1 GB each) are often the only copies. They can be kept in
cloud file storage, such as [Cloudflare R2](https://developers.cloudflare.com/r2/):

1. Make a **private** bucket, and a key with *Object Read & Write* for only
   that bucket.
2. Add it to rclone as an S3 remote (`rclone config`: type `s3`, provider
   `Cloudflare`, endpoint `https://<account id>.r2.cloudflarestorage.com`,
   `acl = private`, `no_check_bucket = true`). In Docker, run that as
   `docker compose run --rm web rclone config`. Never commit the key.
3. Add the bucket to your config's `[settings]`:

   ```toml
   video_store = "r2:dcc-games"
   ```

From then on, each game's video is copied there once it's processed, and the
copy's size is checked. `dcc-segment upload CONFIG` copies the videos of games
processed earlier; `dcc-segment run` also retries failed ones.

`dcc-segment web` does both too, a few minutes after it starts and then every
six hours.

If a game's `game.mp4` isn't on your disk, the web app plays the stored copy,
and fetches it for as long as a re-run or a correction needs it. The browser gets it straight from the store through a
private link, which works for 12 hours for anyone who has it. Deleting a game's
folder leaves its video in the store.

### Freeing disk space

Nothing is removed from your disk unless you also set how long to keep it:

```toml
keep_days = 14             # 0, the default, keeps everything
```

A game's video is then removed from the disk once it has been in the store
that long and the game's throws haven't changed since, and its clips once they
haven't been used for that long. That leaves about 20 MB per game. Right
before, the stored copy is checked: its size, and that it opens and is as long
as the game. With `upload` set, a game also has to be uploaded first.

Clips are cut again from the stored video when someone downloads or analyzes
them, which takes about a second each. The stored video is then the only copy,
so don't empty the bucket, and consider a
[bucket lock](https://developers.cloudflare.com/r2/buckets/bucket-locks/).

`dcc-segment run` and `dcc-segment web` clean up by themselves. To see what would
go, or to do it now:

```bash
dcc-segment cleanup config/my_games.toml --dry-run
dcc-segment cleanup config/my_games.toml --days 3    # instead of keep_days
```

## Config reference

```toml
[settings]                 # optional; defaults shown
output_dir = "games"       # relative to the folder you run from
preroll_min = 15           # start the cut this early (games often start before the draw time)
settle_min = 15            # wait this long after the draw window before fetching
max_age_days = 21          # stop retrying a game after this (raise it for old games)
clips = true               # cut one clip per throw
upload = ""                # rclone destination, e.g. "gdrive:DCC Clips" ("" = off)
upload_video = false       # also upload the full game video
video_store = ""           # keep the full videos here, e.g. "r2:dcc-games" ("" = only on disk)
keep_days = 0              # with video_store: remove videos and clips from the disk after this many days (0 = never)

[[draw]]                   # one game
name = "Wednesday Doubles 2026-12-02"
start = "2026-12-02T07:00"
sheet = 4                  # a number, "1,3", or "all"
stones_per_end = 10        # 16 = fours (default), 10 = doubles
duration_min = 120         # minutes after the draw start to keep (default 135)
preroll_min = 20           # per-game override of the setting

[[league]]                 # your weekly game, processed by itself (separate from the web app's Leagues);
                           # checks the last two weeks of occurrences
name = "Tuesday Evening"
weekday = "tue"
time = "19:00"
sheet = 3
```

There are two worked examples: [`config/example.toml`](config/example.toml)
for a season and [`config/example-past-games.toml`](config/example-past-games.toml)
for games already played. Your own configs in `config/` are not committed to
git.

## Commands

| Command | What it does |
|---|---|
| `dcc-segment run CONFIG` | Fetch and analyse every finished game in the config that has no results yet. Use `--dry-run` to only show what it would do, `--game TEXT` to only run games whose name contains TEXT, and `--redo` to re-analyse games that already have results (reusing the downloaded video). |
| `dcc-segment analyse VIDEO OUT_DIR` | Analyse a video file you already have. Use `--stones-per-end 10` for doubles and `--no-clips` to skip cutting clips. |
| `dcc-segment web` | Open the web app. `--port`, `--host` (`0.0.0.0` to accept other machines), `--output-dir`, `--config` for settings, `--no-browser`. |
| `dcc-segment schedule install CONFIG` | Run that config every hour in the background (macOS launchd; on other systems it prints a crontab line). |
| `dcc-segment schedule list` / `uninstall [CONFIG]` | Show or remove scheduled jobs. |
| `dcc-segment schedule run CONFIG` | Run that config now and then hourly in the foreground (`--every MIN` to change), for Docker or a server. |
| `dcc-segment record --name N --sheet S --start T` | Record a live stream instead of using the replay (only needed if replays stop being available). |
| `dcc-segment upload CONFIG` | Upload processed games not yet uploaded to the config's `upload` destination. `--to REMOTE` to override it, `--game TEXT`, `--force` to upload again, `--dry-run`. |
| `dcc-segment cleanup CONFIG` | Remove videos and clips from the disk that the video store has, after `keep_days`. `--days N` instead of that, `--game TEXT`, `--dry-run`. |
| `dcc-segment doctor` | Check that ffmpeg and yt-dlp are available. |

## Output

For each game and sheet: `games/<date>_<time>_<name>/sheet<N>/`

- `clips/E03_S07_yellow.mp4`: one clip per throw, from about 5 s before the
  release until the stone settles (20–40 s). Clip starts snap to the video's
  keyframes, so a clip can begin up to 5 s earlier.
- `throws.csv`: one row per throw, with these columns:
  - `end`, `stone`, `team`: which throw it is.
  - `time_s`, `timestamp`: position in `game.mp4`.
  - `direction`: `to_scoreboard_end` or `to_window_end`.
  - `clip`: the clip's file name.
  - `check`: problems with the throw's end, such as an undetected stone
    (which has no clip) or an uncertain colour.
  - `flag`: problems with that one throw, such as a stone that looked the
    other colour, or `suspect` for practice or post-game throws (no clip).
- `review.jpg`: a contact sheet with, for each throw, the delivery and the
  target house afterwards. It's the quickest way to eyeball the labels.
- `game.mp4`: the downloaded game, plus `source.json` (which replay was used)
  and `features/` (cached analysis; delete it to recompute). Sheets analysed
  before this layout have `motion.npy` and `occupancy.npy` instead; they are
  picked up automatically.
- `detected.csv`: what was detected, before manual corrections. `throws.csv`
  includes them.
- `shots/`: what throws did to the stones, for throws analysed on the game's page.
- `analysis.json`: which version of the detection made the results, and when.
- `upload.json`: where and when the sheet was uploaded (only with `upload`).
- `video.json`: where the full video is stored (only with `video_store`).

Disk use is roughly 0.7 GB per game video plus 0.6 GB of clips.

## How it works

The club's stream shows four fixed camera views: an end camera looking at
each house, plus two overhead house cameras. Everything is measured from those
views.

1. **Ends.** The tool counts yellow stones in each house over time. An end is
   over when its house is cleared, and it was played toward that house. Where
   that signal is missing (before or after the game), the direction of play
   comes from motion instead: the two end cameras face each other, so a
   throw sets off movement at the delivery end first and the far end a few
   seconds later.
   If throws keep going to a house after it seemed cleared, the end is taken
   to finish when the house next empties.
2. **Possible throws.** Movement at the delivery end, followed by movement in
   the target house 8–30 s later; or the thrower sliding out from the hack,
   seen from above. This also catches people walking down the sheet or
   cleaning the ice.
3. **Stone colour.** Just after release, the stone slides toward the
   delivery-end camera across open ice. The tool finds it (a grey granite
   body with a coloured handle on bare ice, moving) and reads the handle
   colour over several frames.
4. **Labelling.** For each end, the tool picks which possible throws are real
   and numbers them, choosing the labelling that fits all the evidence best.
   A stone seen being delivered is the strongest sign of a real throw.
   Colours alternate and an end has 16 throws (10 in doubles), so two
   same-colour throws in a row mean one went undetected between them, and the
   numbering skips it. In doubles, the pre-placed stones also tell which team
   throws first (the team whose stone is the guard).
5. **Clips** are cut from the downloaded game with ffmpeg, without
   re-encoding.

Code: [`src/dcc_segmenter/`](src/dcc_segmenter/) (Python) and
[`frontend/`](frontend/) (React web app).

- `config.py`: reads the config file.
- `replays.py`: finds and downloads replays.
- `pipeline.py`: runs the analysis steps for one video.
- `features/`: measurements over time (motion, movement seen from above, house stone counts, delivered stone colour), cached per sheet.
- `detect/`: turns features into evidence (motion bursts, slides, house clears, stone colour).
- `infer/`: turns evidence into throws, ends, stone numbers and colours. What counts for or against a labelling is in `infer/terms.py`.
- `handle.py`: finds the delivered stone and reads its colour.
- `output.py`: clips and the review sheet.
- `shots.py`: stones before and after a throw, for the game page. `eval/shots.py` trains and checks its stone classifier (`shots_model.json`).
- `corrections.py`: applies manual corrections to a game's results, and keeps them through a re-run.
- `scheduler.py`: the hourly job (launchd, cron, or a foreground loop).
- `upload.py`: uploads with rclone.
- `videostore.py`: keeps the full videos in cloud file storage.
- `clips.py`: makes a throw's clip when it's needed.
- `tidy.py`: frees disk space (`keep_days`).
- `web/app.py`: the web app's API (FastAPI).
- `web/leagues.py`: the leagues' draw times and rules, for the web app.
- `live.py`: live recording.
- `io/layout.py`: the camera panel positions, and which panel shows what for each direction of play.
- `io/video.py`: reading frames from a game video.
- `io/calibration.py`: per-sheet calibration data (`calibration.json`).
- `model.py`: the game, its ends and throws, as data; `throws.csv` is written from it.

The code is being reorganised in phases; see [docs/architecture.md](docs/architecture.md).

## Accuracy

Measured with `dcc-segment eval pipeline` on two games from December 2026
checked by hand, throw by throw:

| | Fours, Sheet 2 (6 ends) | Doubles, Sheet 4 (6 ends) |
|---|---|---|
| Throws found | 96 of 96 | 60 of 60 |
| False throws | 0 | 0 |
| Stone number and colour right, of throws found | 96 of 96 | 60 of 60 |

- The settings were chosen with these two games in view, so expect somewhat
  less on others. In five more fours games without labels, all 35 ends
  have all 16 throws.
- If a throw isn't found, the `check` column names it, and the numbering
  skips it.

## Limitations

- The tool relies on the club's camera layout and YouTube channel. Streams
  must be titled "Sheet N". A "Sheet N" stream that actually shows all sheets
  in one mosaic is detected and skipped.
- It was tuned on Sheets 1, 2 and 4 under December 2026 lighting. Other
  sheets, or a changed camera layout, may need adjustments (see
  `io/layout.py` and the thresholds in `infer/` and `handle.py`).
- Finding ends from the houses needs yellow stones in the house at the end
  of an end. An end finishing with only red stones falls back to the motion
  direction.
- A stone hidden by a broom or sweeper for the whole delivery can't be read
  directly. Its colour then comes from alternation.
- Replays have to still be on YouTube. The club has kept them so far.

## Development

```bash
pip install -e ".[dev]"
pytest                              # unit tests (no video needed)
dcc-segment eval counts             # throws per end on every analysed sheet in games/
dcc-segment eval pipeline -v        # the pipeline vs hand-checked labels (labels/)
dcc-segment eval detectors          # each detector vs the labels
dcc-segment eval scores             # the end scores read from the scoreboard vs labels/scores.csv
```

`eval pipeline` runs the current code on each labelled sheet (without
touching its folder) and exits with an error if any score is worse than
`labels/baseline.json`. See [labels/README.md](labels/README.md) for the
labels format and how to check them.

The frontend is React + TypeScript built with Vite. You only need Node.js to
change it; the built files are committed in `src/dcc_segmenter/web/static/`,
so `pip install` users don't need Node.

```bash
cd frontend
npm install
npm run dev      # http://localhost:5173, with live reload; API calls go to a running `dcc-segment web`
npm run build    # writes the production bundle into src/dcc_segmenter/web/static/
```

The API is documented at <http://127.0.0.1:8765/api/docs> while the app is
running.
