"""Run `dcc-segment run CONFIG` every hour.

macOS: installs a launchd agent (~/Library/LaunchAgents/com.dcc-segmenter.<name>.plist)
that runs at load and hourly, wrapped in `caffeinate -i` so the Mac stays awake
while a run is going. The Mac doesn't need to be on during games: a missed
hour runs at the next wake. The config is re-read on every run, so editing it
needs no reinstall. Other systems: prints a crontab line to add instead.

`loop()` (`dcc-segment schedule run CONFIG`) does the same in the foreground,
for containers and servers where a process supervisor keeps it running.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import platform
import plistlib
import shlex
import subprocess
import sys
import time
from pathlib import Path

from . import config

AGENTS = Path.home() / "Library" / "LaunchAgents"
PREFIX = "com.dcc-segmenter."
LEGACY_PREFIX = "com.curling-analysis."     # jobs from the pre-package scripts
INTERVAL = 3600


def _label(config_path: Path) -> str:
    return PREFIX + "".join(c if c.isalnum() or c in "-_" else "-" for c in config_path.stem)


def _command(config_path: Path) -> list[str]:
    return [sys.executable, "-m", "dcc_segmenter", "run", str(config_path)]


def _launchctl(*args):
    return subprocess.run(["launchctl", *args], capture_output=True, text=True)


def _unload(path: Path, backup_dir: Path | None = None):
    _launchctl("bootout", f"gui/{os.getuid()}", str(path))
    if backup_dir and path.exists():
        backup_dir.mkdir(parents=True, exist_ok=True)
        (backup_dir / f"{path.stem}.{dt.datetime.now():%Y%m%d-%H%M%S}.plist").write_bytes(path.read_bytes())
    path.unlink(missing_ok=True)


def install(config_path) -> str:
    config_path = Path(config_path).resolve()
    settings, _ = config.load(config_path)          # fail now on a bad config
    workdir = Path.cwd()
    logs = (workdir / settings.output_dir / "logs").resolve()
    logs.mkdir(parents=True, exist_ok=True)
    if platform.system() != "Darwin":
        line = (f"0 * * * * cd {shlex.quote(str(workdir))} && "
                f"{shlex.join(_command(config_path))} >> {shlex.quote(str(logs / 'replays.log'))} 2>&1")
        return "Not macOS: add this line with `crontab -e`:\n" + line
    AGENTS.mkdir(parents=True, exist_ok=True)
    for old in sorted(AGENTS.glob(LEGACY_PREFIX + "*.plist")):
        _unload(old, backup_dir=logs / "removed_jobs")
    label = _label(config_path)
    path = AGENTS / f"{label}.plist"
    if path.exists():
        _unload(path)
    path.write_bytes(plistlib.dumps({
        "Label": label,
        "ProgramArguments": ["/usr/bin/caffeinate", "-i", *_command(config_path)],
        "StartInterval": INTERVAL,
        "RunAtLoad": True,
        "WorkingDirectory": str(workdir),
        "EnvironmentVariables": {"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"},
        "StandardOutPath": str(logs / "replays.log"),
        "StandardErrorPath": str(logs / "replays.log"),
    }))
    r = _launchctl("bootstrap", f"gui/{os.getuid()}", str(path))
    if r.returncode:
        raise RuntimeError(f"failed to load {path.name}: {r.stderr.strip()}")
    return (f"installed {label}: runs hourly for {config_path}\n"
            f"output: {(workdir / settings.output_dir).resolve()}\nlog: {logs / 'replays.log'}")


def installed() -> list[Path]:
    if not AGENTS.exists():
        return []
    return sorted(AGENTS.glob(PREFIX + "*.plist")) + sorted(AGENTS.glob(LEGACY_PREFIX + "*.plist"))


def describe() -> str:
    jobs = installed()
    if not jobs:
        return "no scheduled jobs installed"
    lines = []
    for p in jobs:
        pl = plistlib.loads(p.read_bytes())
        lines.append(f"{pl['Label']}: every {pl.get('StartInterval', '?')} s: "
                     f"{' '.join(pl['ProgramArguments'][2:])}")
    return "\n".join(lines)


def uninstall(config_path=None) -> str:
    jobs = installed()
    if config_path:
        label = _label(Path(config_path).resolve())
        jobs = [p for p in jobs if p.stem == label]
    for p in jobs:
        _unload(p)
    return "\n".join(f"removed {p.stem}" for p in jobs) or "nothing to remove"


def loop(config_path, interval: int = INTERVAL):
    """Run the config now and then every `interval` seconds, forever.
    A failed run is logged and retried at the next interval."""
    from . import replays
    log = logging.getLogger(__name__)
    config.load(config_path)                        # fail now on a bad config
    log.info("running %s every %d min", config_path, interval // 60)
    while True:
        started = time.monotonic()
        try:
            replays.process(config_path)
        except Exception:
            log.exception("run failed; retrying in %d min", interval // 60)
        time.sleep(max(60.0, interval - (time.monotonic() - started)))
