"""Settings in ~/.config/maps-notion-backup/config.json; the Notion token in the desktop keyring
(libsecret via secret-tool), or in the config file (mode 600) when no keyring is available."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import asdict, dataclass, field

from paths import CONFIG_DIR

PATH = CONFIG_DIR / "config.json"
SECRET_ATTRS = ["service", "maps-notion-backup", "key", "notion-token"]


@dataclass
class ListEntry:
    url: str
    id: str = ""
    title: str = ""                  # current list title, used as the tag
    old_titles: list[str] = field(default_factory=list)   # earlier titles, so renamed tags get cleaned up
    count: int = 0
    last_synced: str = ""


@dataclass
class Config:
    database: str = ""
    lists: list[ListEntry] = field(default_factory=list)
    fetch_details: bool = True
    removed_tags: list[str] = field(default_factory=list)   # lists removed since the last sync, to clean up
    token_in_file: str = ""          # only used when the keyring isn't available

    @classmethod
    def load(cls) -> "Config":
        try:
            raw = json.loads(PATH.read_text())
        except (OSError, ValueError):
            return cls()
        lists = [ListEntry(**e) for e in raw.pop("lists", [])]
        return cls(lists=lists, **{k: v for k, v in raw.items() if k in cls.__dataclass_fields__})

    def save(self) -> None:
        tmp = PATH.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(asdict(self), f, indent=2, ensure_ascii=False)
        tmp.replace(PATH)

    # --- token ---------------------------------------------------------------------------
    def get_token(self) -> str:
        if shutil.which("secret-tool"):
            r = subprocess.run(["secret-tool", "lookup", *SECRET_ATTRS], capture_output=True, text=True)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.strip()
        return self.token_in_file

    def set_token(self, token: str) -> str:
        """Returns where the token was stored."""
        token = token.strip()
        if shutil.which("secret-tool"):
            r = subprocess.run(["secret-tool", "store", "--label=Maps → Notion backup token", *SECRET_ATTRS],
                               input=token, capture_output=True, text=True)
            if r.returncode == 0:
                self.token_in_file = ""
                self.save()
                return "keyring"
        self.token_in_file = token
        self.save()
        return "config file"
