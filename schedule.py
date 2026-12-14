"""Automatic syncs through a systemd user timer.

The timer fires at the chosen time (daily or weekly), every hour, and a few minutes after login or wake-up, and
`app.py --auto` decides whether to sync: only when a scheduled time has passed since the last good sync (for
hourly: an hour since it), the computer is online and, if asked, on AC power. A run that's skipped or fails is
simply tried again an hour later, so a laptop that was asleep or on battery at 9:00 syncs soon after.
"""
from __future__ import annotations

import datetime as dt
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from config import Config

UNIT = "maps-notion-backup"
UNIT_DIR = Path.home() / ".config/systemd/user"
APP = Path(__file__).resolve().parent / "app.py"
INTERVALS = {"hourly": 3600, "daily": 86400, "weekly": 7 * 86400}
SLACK = 10 * 60        # a run counts as due a little early, so timer jitter doesn't push it a whole hour back


# --- conditions -----------------------------------------------------------------------------
def on_ac_power(supplies: Path = Path("/sys/class/power_supply")) -> bool:
    """True when plugged in, or when the computer has no system battery (a desktop)."""
    battery, plugged = False, False
    for d in supplies.glob("*") if supplies.exists() else []:
        try:
            kind = (d / "type").read_text().strip()
            scope = (d / "scope").read_text().strip() if (d / "scope").exists() else "System"
            if scope == "Device":           # a mouse or headset battery, not the computer's
                continue
            if kind == "Battery":
                battery = True
            elif (d / "online").exists() and (d / "online").read_text().strip() == "1":
                plugged = True
        except OSError:
            continue
    return plugged or not battery


def online() -> bool:
    try:
        socket.create_connection(("api.notion.com", 443), timeout=5).close()
        return True
    except OSError:
        return False


DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def at_time(cfg: Config) -> tuple[int, int]:
    """The configured time of day as (hour, minute), 09:00 if it can't be read."""
    try:
        h, m = (int(v) for v in cfg.auto_time.split(":"))
        if 0 <= h < 24 and 0 <= m < 60:
            return h, m
    except (ValueError, AttributeError):
        pass
    return 9, 0


def last_slot(cfg: Config, now: float) -> float:
    """The latest scheduled daily/weekly time at or before now."""
    h, m = at_time(cfg)
    t = dt.datetime.fromtimestamp(now).replace(hour=h, minute=m, second=0, microsecond=0)
    weekly = cfg.auto_interval == "weekly"
    if weekly:
        t -= dt.timedelta(days=(t.weekday() - cfg.auto_day % 7) % 7)
    if t.timestamp() > now:
        t -= dt.timedelta(days=7 if weekly else 1)
    return t.timestamp()


def due(cfg: Config, now: float | None = None) -> bool:
    now = now or time.time()
    if cfg.auto_interval == "hourly":
        return now - cfg.last_sync_ok >= INTERVALS["hourly"] - SLACK
    if cfg.auto_interval in INTERVALS:
        # a sync shortly before the scheduled time (by hand, say) counts for it
        return cfg.last_sync_ok < last_slot(cfg, now) - SLACK
    return False


def describe(cfg: Config) -> str:
    """When automatic syncs happen, for the UI."""
    h, m = at_time(cfg)
    if cfg.auto_interval == "daily":
        return f"Every day at {h:02d}:{m:02d}"
    if cfg.auto_interval == "weekly":
        return f"Every {DAYS[cfg.auto_day % 7]} at {h:02d}:{m:02d}"
    return ""


# --- systemd units --------------------------------------------------------------------------
def _systemctl(*args) -> subprocess.CompletedProcess:
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True)


def available() -> bool:
    return shutil.which("systemctl") is not None


def _unit_path(p) -> str:
    """A path for a unit file: systemd reads % as a specifier and \\ and " as escapes."""
    return str(p).replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")


def install(cfg: Config) -> str:
    """Writes or removes the timer to match the config. Returns a short status for the UI."""
    service, timer = UNIT_DIR / f"{UNIT}.service", UNIT_DIR / f"{UNIT}.timer"
    if cfg.auto_interval not in INTERVALS:
        if timer.exists():
            _systemctl("disable", "--now", f"{UNIT}.timer")
        for f in (service, timer):
            f.unlink(missing_ok=True)
        _systemctl("daemon-reload")
        return "Automatic sync is off"
    UNIT_DIR.mkdir(parents=True, exist_ok=True)
    service.write_text(f"""[Unit]
Description=Maps to Notion: automatic sync
After=network-online.target

[Service]
Type=oneshot
ExecStart="{_unit_path(sys.executable)}" "{_unit_path(APP)}" --auto
Nice=10
IOSchedulingClass=idle
TimeoutStartSec=2h
""")
    h, m = at_time(cfg)
    day = f"{DAYS[cfg.auto_day % 7]} " if cfg.auto_interval == "weekly" else ""
    at = f"OnCalendar={day}*-*-* {h:02d}:{m:02d}:00\n" if cfg.auto_interval != "hourly" else ""
    timer.write_text(f"""[Unit]
Description=Maps to Notion: check whether a sync is due

[Timer]
OnStartupSec=5min
OnCalendar=hourly
{at}RandomizedDelaySec=1min
Persistent=true

[Install]
WantedBy=timers.target
""")
    _systemctl("daemon-reload")
    r = _systemctl("enable", "--now", f"{UNIT}.timer")
    if r.returncode != 0:
        return f"⚠ Couldn't start the timer: {r.stderr.strip()}"
    return "on"


# --- the automatic run ----------------------------------------------------------------------
def _notify(title: str, body: str):
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "--app-name=Maps to Notion", "--icon=io.github.farprince.MapsNotionBackup",
                        title, body], capture_output=True, timeout=30)


def _record(result: str, problem: str = ""):
    """Saves the result for the window, and notifies once when a problem starts (not every hour)."""
    from config import edit
    first = {}

    def change(c):
        first["v"] = not c.last_auto_result.startswith("⚠")
        c.last_auto_result = result

    edit(change)
    if problem and first["v"]:
        _notify("Maps to Notion couldn't sync", problem)


def run_auto() -> int:
    from notion import NotionError
    from sync import Cancelled, SyncBusy, Syncer

    cfg = Config.load()
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    if not due(cfg):
        print("Not due yet")
        return 0
    if cfg.auto_ac_only and not on_ac_power():
        print("On battery; trying again in an hour")
        return 0
    if not online():
        print("Offline; trying again in an hour")
        return 0
    try:
        plan = Syncer(cfg, log=print, progress=lambda m, f: None, cancel=threading.Event()).run(dry=False)
    except SyncBusy:
        print("Another sync is running")
        return 0
    except (Cancelled, KeyboardInterrupt):
        return 1
    except Exception as e:  # noqa: BLE001 — report anything, then retry next hour
        msg = str(e) if isinstance(e, NotionError) else f"{type(e).__name__}: {e}"
        print(f"⚠ {msg}", file=sys.stderr)
        _record(f"⚠ {stamp}: {msg}", msg)
        return 1
    if plan.problems:
        # The rest was synced, but a list that keeps failing would otherwise go unnoticed.
        msg = "; ".join(plan.problems)
        _record(f"⚠ {stamp}: {plan.summary()}. {msg}", msg)
        return 1
    _record(f"{stamp}: {plan.summary()}")
    return 0
