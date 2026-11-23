"""Settings in ~/.config/maps-notion-backup/config.json; the Notion token in the desktop keyring
(libsecret via secret-tool), or in the config file (mode 600) when no keyring is available."""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field, fields

from paths import CONFIG_DIR

PATH = CONFIG_DIR / "config.json"
LOCK = CONFIG_DIR / "config.lock"
SECRET_TIMEOUT = 20      # seconds; a locked or stuck keyring mustn't hang the window or the timer run
SECRET_ATTRS = ["service", "maps-notion-backup", "key", "notion-token"]


@dataclass
class ListEntry:
    url: str
    id: str = ""
    title: str = ""                  # current list title, used as the tag
    old_titles: list[str] = field(default_factory=list)   # earlier titles, so renamed tags get cleaned up
    count: int = 0
    suspect_count: int = 0           # a sudden shrink seen once; accepted when the next sync sees it again
    last_synced: str = ""


@dataclass
class Config:
    database: str = ""
    lists: list[ListEntry] = field(default_factory=list)
    fetch_details: bool = True
    removed_tags: list[str] = field(default_factory=list)   # lists removed since the last sync, to clean up
    token_in_file: str = ""          # only used when the keyring isn't available
    auto_interval: str = "off"       # off, hourly, daily or weekly (see schedule.py)
    auto_ac_only: bool = True        # automatic syncs only when plugged in
    auto_time: str = "09:00"         # time of day for daily and weekly syncs
    auto_day: int = 0                # weekday for weekly syncs, 0 = Monday
    last_sync_ok: float = 0.0        # when a real sync last read every list and finished (epoch seconds)
    last_auto_result: str = ""       # what the last automatic sync did

    @classmethod
    def load(cls) -> "Config":
        try:
            text = PATH.read_text()
        except FileNotFoundError:
            return cls()
        try:
            raw = json.loads(text)
            keys = {f.name for f in fields(ListEntry)}
            lists = [ListEntry(**{k: v for k, v in e.items() if k in keys}) for e in raw.pop("lists", [])]
            return cls(lists=lists, **{k: v for k, v in raw.items() if k in cls.__dataclass_fields__ and k != "lists"})
        except (ValueError, TypeError, AttributeError) as e:
            # Keep the unreadable file for recovery instead of letting the next save overwrite it.
            bad = PATH.with_name("config.json.bad")
            with contextlib.suppress(OSError):
                PATH.replace(bad)
            print(f"⚠ The settings file couldn't be read ({e}); it was moved to {bad}", file=sys.stderr)
            return cls()

    def save(self) -> None:
        """Writes the whole config. Code that changes part of it should use edit(), so it doesn't overwrite
        what another process (the window or the automatic sync) saved in the meantime."""
        with _locked():
            self._write()

    def _write(self) -> None:
        fd, tmp = tempfile.mkstemp(dir=PATH.parent, prefix=".config-", suffix=".tmp")   # mode 600
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(asdict(self), f, indent=2, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, PATH)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise

    # --- token ---------------------------------------------------------------------------
    def get_token(self) -> str:
        if shutil.which("secret-tool"):
            try:
                r = subprocess.run(["secret-tool", "lookup", *SECRET_ATTRS], capture_output=True, text=True,
                                   timeout=SECRET_TIMEOUT)
                if r.returncode == 0 and r.stdout.strip():
                    return r.stdout.strip()
            except subprocess.TimeoutExpired:
                pass
        return self.token_in_file

    def set_token(self, token: str) -> str:
        """Returns where the token was stored."""
        token = token.strip()
        if shutil.which("secret-tool"):
            try:
                r = subprocess.run(["secret-tool", "store", "--label=Maps → Notion backup token", *SECRET_ATTRS],
                                   input=token, capture_output=True, text=True, timeout=SECRET_TIMEOUT)
            except subprocess.TimeoutExpired:
                # Don't quietly fall back to a plain file because the keyring is stuck.
                raise RuntimeError("The keyring didn't answer. Unlock it (or restart it) and save again.") from None
            if r.returncode == 0:
                self.token_in_file = ""
                edit(lambda c: setattr(c, "token_in_file", ""))
                return "keyring"
        self.token_in_file = token
        edit(lambda c: setattr(c, "token_in_file", token))
        return "config file"


@contextlib.contextmanager
def _locked():
    with open(LOCK, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def edit(change) -> Config:
    """Loads the config, applies change(cfg) and saves it, all under a lock shared with other processes.
    Returns the saved config."""
    with _locked():
        cfg = Config.load()
        change(cfg)
        cfg._write()
    return cfg
