"""Install the hourly replay job (macOS launchd).

    python install_schedule.py              # install (or refresh) the hourly job
    python install_schedule.py --list       # show installed curling jobs
    python install_schedule.py --uninstall  # remove them

One job, com.curling-analysis.replays, runs process_pending.py every hour
(and at login/load). It reads schedule.toml each time, so editing
schedule.toml needs no reinstall. The Mac does not need to be awake during
games: a missed hour simply runs at the next wake.

Any other com.curling-analysis.* job (e.g. older per-draw live-capture jobs)
is removed on install; a copy of each is kept in games/logs/removed_jobs/.
"""
import argparse, datetime as dt, os, plistlib, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
AGENTS = Path.home() / "Library" / "LaunchAgents"
PREFIX = "com.curling-analysis."
LABEL = PREFIX + "replays"
INTERVAL = 3600


def plist():
    logs = ROOT / "games" / "logs"
    return {
        "Label": LABEL,
        "ProgramArguments": ["/usr/bin/caffeinate", "-i",  # stay awake while a run is going
                             str(ROOT / ".venv" / "bin" / "python"),
                             str(ROOT / "process_pending.py")],
        "StartInterval": INTERVAL,
        "RunAtLoad": True,
        "WorkingDirectory": str(ROOT),
        "EnvironmentVariables": {"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"},
        "StandardOutPath": str(logs / "replays.log"),
        "StandardErrorPath": str(logs / "replays.log"),
    }


def installed():
    return sorted(AGENTS.glob(PREFIX + "*.plist"))


def launchctl(*args):
    return subprocess.run(["launchctl", *args], capture_output=True, text=True)


def unload(path, keep_copy=True):
    launchctl("bootout", f"gui/{os.getuid()}", str(path))
    if keep_copy and path.exists():  # removed jobs are kept, not lost
        bak = ROOT / "games" / "logs" / "removed_jobs"
        bak.mkdir(parents=True, exist_ok=True)
        (bak / f"{path.stem}.{dt.datetime.now():%Y%m%d-%H%M%S}.plist").write_bytes(path.read_bytes())
    path.unlink(missing_ok=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--uninstall", action="store_true")
    a = ap.parse_args()

    if a.list:
        for p in installed():
            pl = plistlib.loads(p.read_bytes())
            when = pl.get("StartInterval") or pl.get("StartCalendarInterval")
            print(p.name, when, " ".join(pl["ProgramArguments"][3:]))
        if not installed():
            print("no curling jobs installed")
        return
    if a.uninstall:
        for p in installed():
            unload(p)
            print("removed", p.name)
        return

    (ROOT / "games" / "logs").mkdir(parents=True, exist_ok=True)
    AGENTS.mkdir(parents=True, exist_ok=True)
    for p in installed():
        if p.stem != LABEL:
            unload(p)
            print("removed", p.name, "(copy kept in games/logs/removed_jobs/)")
    path = AGENTS / f"{LABEL}.plist"
    if path.exists():
        unload(path, keep_copy=False)
    path.write_bytes(plistlib.dumps(plist()))
    r = launchctl("bootstrap", f"gui/{os.getuid()}", str(path))
    if r.returncode:
        sys.exit(f"failed to load {path.name}: {r.stderr.strip()}")
    print(f"installed {LABEL}: runs process_pending.py every {INTERVAL // 60} min; "
          f"log: games/logs/replays.log")


if __name__ == "__main__":
    main()
