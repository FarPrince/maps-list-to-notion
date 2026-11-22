"""Google's own details for a place (summary blurb, category, address), read from the
rendered place page with the moli headless browser (https://github.com/lexmount/moli).

Best effort: if moli is missing or the page changes, callers get None and carry on.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from cache import JsonCache
from paths import BIN_DIR, CACHE_DIR

# "Reject all" consent state, so EU visitors get the place page instead of the cookie wall.
CONSENT_COOKIE = "SOCS=CAESEwgDEgk0ODE3Nzk3MjQaAmVuIAEaBgiA_LyaBg"
WAIT = "(() => { const h = document.querySelector('h1'); return h && h.textContent.trim().length > 0; })()"
# Google's summary sits in .PYvSYb for businesses and in .jyy7d span.wEvh0b for towns, areas and landmarks
# (cut short with a "More" button). Obfuscated class names, so when they change Description goes empty
# rather than picking up the wrong text.
EXTRACT = r"""
(() => {
  const q = s => document.querySelector(s);
  const h1 = q('h1');
  const addrBtn = q('button[data-item-id="address"]');
  const catBtn = q('button[jsaction*="category"]');
  const sum = q('div[role="main"] .PYvSYb') || q('div[role="main"] .jyy7d span.wEvh0b');
  return JSON.stringify({
    name: h1 ? h1.textContent.trim() : '',
    category: catBtn ? catBtn.textContent.trim() : '',
    address: addrBtn ? (addrBtn.getAttribute('aria-label') || addrBtn.textContent).replace(/^Address:\s*/, '').trim() : '',
    summary: sum ? sum.textContent.trim() : '',
  });
})()
"""
CACHE_VERSION = 3
_cache = JsonCache(CACHE_DIR / "places.json")


@dataclass
class Details:
    description: str
    category: str
    address: str


def find_moli() -> Path | None:
    on_path = shutil.which("moli")
    if on_path:
        return Path(on_path)
    found = sorted(BIN_DIR.glob("moli/*/moli")) + sorted(BIN_DIR.glob("moli/moli"))
    return found[-1] if found else None


def install_moli(progress=lambda msg: None) -> Path:
    """Download the latest moli release for Linux x86_64 into the app's data dir."""
    api = "https://api.github.com/repos/lexmount/moli/releases/latest"
    req = urllib.request.Request(api, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": "maps-notion-backup"})
    with urllib.request.urlopen(req, timeout=30) as r:
        rel = json.load(r)
    asset = next(a for a in rel["assets"] if a["name"] == "moli-x86_64-unknown-linux-gnu.tar.gz")
    progress(f"Downloading moli {rel['tag_name']} ({asset['size'] // 1_000_000} MB)…")
    dest = BIN_DIR / "moli"
    with tempfile.TemporaryDirectory(dir=BIN_DIR) as tmp:
        tgz = Path(tmp) / asset["name"]
        urllib.request.urlretrieve(asset["browser_download_url"], tgz)
        out = Path(tmp) / "x"
        with tarfile.open(tgz) as tf:
            tf.extractall(out, filter="data")
        if dest.exists():
            shutil.rmtree(dest)
        shutil.move(out, dest)
    path = find_moli()
    if not path:
        raise RuntimeError("moli was downloaded but its binary was not found")
    progress(f"Installed moli at {path}")
    return path


def _clean(summary: str) -> str:
    summary = re.sub(r"\s*(\.\.\.|…)\s*More$", "…", summary.strip())
    return "" if summary.lower().startswith("report a problem") else summary


def fetch(cid: str, moli: Path, timeout: float = 45) -> Details | None:
    hit = _cache.get(cid)
    if hit and hit.get("v") == CACHE_VERSION:
        return Details(hit["description"], hit["category"], hit["address"])
    url = f"https://www.google.com/maps?cid={cid}&hl=en&gl=us"
    for attempt in range(2):
        try:
            out = subprocess.run(
                [str(moli), "fetch", "-H", f"Cookie: {CONSENT_COOKIE}", "-H", "Accept-Language: en-US,en",
                 "--wait-script", WAIT, "--eval", EXTRACT, url],
                capture_output=True, text=True, timeout=timeout)
            data = json.loads(out.stdout.strip())
            break
        except (subprocess.TimeoutExpired, ValueError):
            if attempt:
                return None
            time.sleep(2)
    if not data.get("name"):
        return None
    category = data.get("category", "").rstrip("·").strip()
    address = data.get("address", "")
    d = Details(_clean(data.get("summary", "")), category, address)
    _cache.set(cid, {"v": CACHE_VERSION, **d.__dict__})
    return d


def save():
    _cache.save()


if __name__ == "__main__":
    import sys
    m = find_moli() or install_moli(print)
    for c in sys.argv[1:]:
        print(c, fetch(c, m))
    save()
