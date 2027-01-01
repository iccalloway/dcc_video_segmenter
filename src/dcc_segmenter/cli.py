"""dcc-segment: split curling game videos into one clip per thrown stone.

    dcc-segment run CONFIG [--dry-run] [--game TEXT] [--redo]
    dcc-segment analyse VIDEO OUT_DIR [--stones-per-end 10] [--no-clips]
    dcc-segment schedule install CONFIG | list | uninstall [CONFIG] | run CONFIG
    dcc-segment backup CONFIG [--game TEXT] [--dry-run]
    dcc-segment restore CONFIG [--replace]
    dcc-segment cleanup CONFIG [--days N] [--game TEXT] [--dry-run]
    dcc-segment web [--config CONFIG] [--output-dir games] [--host H] [--port 8765]
    dcc-segment record --name NAME --sheet N [--start ...]   (live fallback)
    dcc-segment eval pipeline|detectors|counts|scores [--game TEXT] [-v]   (developer checks)
    dcc-segment doctor
"""
from __future__ import annotations

import argparse
import logging
import shutil
import sys

from . import __version__


def _check_tools() -> list[str]:
    problems = []
    if not shutil.which("ffmpeg"):
        problems.append("ffmpeg not found on PATH (macOS: brew install ffmpeg)")
    try:
        import yt_dlp  # noqa: F401
    except ImportError:
        problems.append("yt-dlp missing from this Python (pip install -e .)")
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(prog="dcc-segment", description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", action="version", version=__version__)
    ap.add_argument("-q", "--quiet", action="store_true", help="only warnings and errors")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("run", help="fetch and analyse every finished game in a config")
    p.add_argument("config", help="games config (TOML), e.g. config/my_games.toml")
    p.add_argument("--dry-run", action="store_true", help="show what would be fetched")
    p.add_argument("--game", metavar="TEXT", help="only games whose name contains TEXT")
    p.add_argument("--redo", action="store_true",
                   help="re-analyse games that already have results (keeps downloaded video)")

    p = sub.add_parser("analyse", aliases=["analyze"], help="analyse a local game video")
    p.add_argument("video")
    p.add_argument("out_dir")
    p.add_argument("--stones-per-end", type=int, default=16, choices=(16, 10),
                   help="16 for fours (default), 10 for doubles")
    p.add_argument("--no-clips", action="store_true", help="skip cutting per-throw clips")

    p = sub.add_parser("backup", help="copy videos, results and corrections to the video store now")
    p.add_argument("config", help="config whose [settings] give video_store")
    p.add_argument("--game", metavar="TEXT", help="only the videos of game folders containing TEXT")
    p.add_argument("--dry-run", action="store_true", help="show what would be copied")

    p = sub.add_parser("restore", help="bring results and corrections back from the video store")
    p.add_argument("config", help="config whose [settings] give video_store")
    p.add_argument("--replace", action="store_true",
                   help="also files that are here but differ (the ones here are kept under another name)")

    p = sub.add_parser("cleanup", help="remove videos and clips from the disk that the video store has")
    p.add_argument("config", help="config whose [settings] give video_store and keep_days")
    p.add_argument("--days", type=float, help="instead of the config's keep_days")
    p.add_argument("--game", metavar="TEXT", help="only game folders containing TEXT")
    p.add_argument("--dry-run", action="store_true", help="show what would be removed")

    p = sub.add_parser("schedule", help="run a config every hour in the background")
    ss = p.add_subparsers(dest="action", required=True)
    ss.add_parser("install", help="install the hourly job").add_argument("config")
    ss.add_parser("list", help="show installed jobs")
    ss.add_parser("uninstall", help="remove jobs (all, or the one for CONFIG)").add_argument(
        "config", nargs="?")
    sr = ss.add_parser("run", help="run in the foreground every hour (for Docker and servers)")
    sr.add_argument("config")
    sr.add_argument("--every", type=int, default=60, metavar="MIN", help="minutes between runs")

    p = sub.add_parser("web", help="open the web app (browse streams, run games, watch and export)")
    p.add_argument("--config", help="take settings (output_dir, channel, ...) from this config")
    p.add_argument("--output-dir", help="where results go (default: games, or the config's)")
    p.add_argument("--labels", help="where the Manual corrections tab saves (default: labels, or the config's)")
    p.add_argument("--host", default="127.0.0.1",
                   help="address to listen on (0.0.0.0 to allow other machines, e.g. in Docker)")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true", help="don't open a browser tab")

    p = sub.add_parser("eval", help="measure the pipeline or its detectors against hand-checked labels")
    p.add_argument("what", choices=("pipeline", "detectors", "counts", "scores"),
                   help="pipeline: throws, numbers, colours, ends vs labels; detectors: one detector "
                        "at a time vs labels; counts: throws per end on every analysed sheet; "
                        "scores: the scoreboard vs labels/scores.csv")
    p.add_argument("--labels", default="labels", help="labels folder (default: labels)")
    p.add_argument("--games", default="games", help="games folder (default: games)")
    p.add_argument("--game", metavar="TEXT", help="only games whose name contains TEXT")
    p.add_argument("--detector", action="append", choices=("motion_bursts", "slides", "delivery_colour"),
                   help="detector(s) to check (default: all)")
    p.add_argument("--existing", action="store_true",
                   help="pipeline: score the sheet's last detection instead of running the pipeline")
    p.add_argument("--baseline", default="labels/baseline.json",
                   help="pipeline: scores to compare with (default: labels/baseline.json)")
    p.add_argument("--save-baseline", action="store_true", help="pipeline: save these scores as the baseline")
    p.add_argument("-v", "--verbose", action="store_true", help="list every disagreement")

    sub.add_parser("record", help="record a draw from the live stream (fallback)", add_help=False)
    sub.add_parser("doctor", help="check that ffmpeg and yt-dlp are available")

    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["record"]:
        from . import live
        return live.main(argv[1:])
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING if a.quiet else logging.INFO,
                        format="[%(asctime)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")

    if a.cmd == "doctor":
        problems = _check_tools()
        print("\n".join(problems) or "ok: ffmpeg and yt-dlp found")
        print("rclone: " + ("found" if shutil.which("rclone") else
                            "not found (only needed for the video_store setting)"))
        return 1 if problems else 0
    if (a.cmd in ("run", "analyse", "analyze", "web")
            or (a.cmd == "schedule" and a.action == "run")) and (problems := _check_tools()):
        sys.exit("\n".join(problems))

    if a.cmd == "eval":
        from pathlib import Path
        from .eval import detectors as ED
        from .eval import pipeline as EP
        if a.what == "counts":
            print("\n".join(ED.end_counts(Path(a.games), a.game)))
            return 0
        if a.what == "scores":
            from .eval import scores as ES
            print("\n".join(ES.evaluate(Path(a.labels), Path(a.games), a.game)))
            return 0
        if a.what == "detectors":
            print("\n".join(ED.evaluate(Path(a.labels), Path(a.games), a.detector or list(ED.DETECTORS), a.game)))
            return 0
        reports = EP.evaluate(Path(a.labels), Path(a.games), rerun=not a.existing, only=a.game)
        for r in reports:
            print("\n".join(r.lines(a.verbose)))
        if a.save_baseline:
            EP.save_baseline(reports, Path(a.baseline))
            print(f"saved baseline to {a.baseline}")
            return 0
        worse = EP.against_baseline(reports, Path(a.baseline))
        if worse:
            print("worse than the baseline:\n  " + "\n  ".join(worse))
            return 1
        return 0

    if a.cmd == "run":
        from . import replays
        replays.process(a.config, dry_run=a.dry_run, only=a.game, redo=a.redo)
    elif a.cmd in ("analyse", "analyze"):
        from . import pipeline
        from .config import Settings
        from .eval.labels import file_for
        pipeline.analyse(a.video, a.out_dir, a.stones_per_end, clips=not a.no_clips,
                         labels=file_for(Settings().labels_dir, a.out_dir))
    elif a.cmd in ("backup", "restore"):
        from . import backup, config, videostore
        settings, _ = config.load(a.config)
        if not settings.video_store:
            sys.exit(f'No video store: add video_store = "REMOTE:BUCKET" to [settings] in {a.config}')
        if not shutil.which("rclone"):
            sys.exit("rclone not found (macOS: brew install rclone), then run `rclone config`")
        if a.cmd == "backup":
            backup.back_up(settings, dry_run=a.dry_run)          # first, as the videos can take hours
            failed = videostore.store_pending(settings, only=a.game, dry_run=a.dry_run)
            # again, with where the videos are
            return 0 if (a.dry_run or backup.back_up(settings)) and not failed else 1
        try:
            differ = backup.restore(settings, replace=a.replace)
        except videostore.StoreError as e:
            sys.exit(f"Couldn't restore: {e}")
        if differ:
            print("\n".join(["Left as they are, but different in the backup (--replace to bring those back):", *differ]))
    elif a.cmd == "cleanup":
        from . import config, tidy
        settings, _ = config.load(a.config)
        if a.days is not None:
            settings.keep_days = a.days
        if not (settings.video_store and settings.keep_days > 0):
            sys.exit(f"Nothing to clean up: this needs video_store and keep_days in {a.config} (or --days)")
        tidy.tidy_all(settings, only=a.game, dry_run=a.dry_run)
    elif a.cmd == "web":
        try:
            from .web.app import serve
        except ImportError:
            sys.exit('The web app needs extra packages: pip install -e ".[web]"')
        from pathlib import Path
        from . import config
        if a.config and not Path(a.config).exists():
            # e.g. Docker passes config/schedule.toml before anyone has made one
            logging.warning("no config at %s: using default settings", a.config)
            a.config = None
        settings = config.load(a.config)[0] if a.config else config.Settings()
        if a.output_dir:
            settings.output_dir = Path(a.output_dir)
        if a.labels:
            settings.labels_dir = Path(a.labels)
        serve(settings, host=a.host, port=a.port, open_browser=not a.no_browser)
    elif a.cmd == "schedule":
        from . import scheduler
        if a.action == "install":
            print(scheduler.install(a.config))
        elif a.action == "run":
            scheduler.loop(a.config, a.every * 60)
        elif a.action == "list":
            print(scheduler.describe())
        else:
            print(scheduler.uninstall(a.config))
    return 0


if __name__ == "__main__":
    sys.exit(main())
