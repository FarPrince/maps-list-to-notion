"""Where the app keeps its config, caches and the moli binary."""
import os
from pathlib import Path

APP = "maps-notion-backup"
CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / APP
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / APP
DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / APP
BIN_DIR = DATA_DIR / "bin"

for d in (CONFIG_DIR, CACHE_DIR, BIN_DIR):
    d.mkdir(parents=True, exist_ok=True)
CONFIG_DIR.chmod(0o700)     # holds the Notion token when there's no keyring
