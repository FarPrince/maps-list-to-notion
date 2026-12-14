"""Google's own details for a place (summary blurb, category, address), read from the
rendered place page with the moli headless browser (https://github.com/lexmount/moli).

Best effort: if moli is missing or the page changes, callers get None and carry on.
"""
from __future__ import annotations

import hashlib
import json
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile
import threading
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
DAY = 86400
DETAILS_TTL_DAYS = 90
MISS_RETRY_DAYS = 7
_cache = JsonCache(CACHE_DIR / "places.json")
_stats = {"ok": 0, "miss": 0}
_stats_lock = threading.Lock()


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


# A fixed moli release, checked against its SHA-256, so a new (or tampered) release is never run unseen and
# a changed command line can't silently break the lookups. Bump both together after testing a new version.
MOLI_VERSION = "v1.1.27"
MOLI_SHA256 = {
    "x86_64": "2ede138ca107f16313183be06ef137c0760eaeb83598570d7f4a4263595cd1a6",
    "aarch64": "f33ce375155f36beea672f9f45785a09ab8913c69955b166c7a479712b8456ad",
}


def install_moli(progress=lambda msg: None) -> Path:
    """Download the pinned moli release into the app's data dir and verify it."""
    arch = platform.machine()
    if arch not in MOLI_SHA256:
        raise RuntimeError(f"moli has no Linux build for {arch}")
    name = f"moli-{arch}-unknown-linux-gnu.tar.gz"
    url = f"https://github.com/lexmount/moli/releases/download/{MOLI_VERSION}/{name}"
    progress(f"Downloading moli {MOLI_VERSION}…")
    dest = BIN_DIR / "moli"
    with tempfile.TemporaryDirectory(dir=BIN_DIR) as tmp:
        tgz = Path(tmp) / name
        h = hashlib.sha256()
        req = urllib.request.Request(url, headers={"User-Agent": "maps-notion-backup"})
        with urllib.request.urlopen(req, timeout=60) as r, open(tgz, "wb") as f:
            while chunk := r.read(1 << 16):
                h.update(chunk)
                f.write(chunk)
        if h.hexdigest() != MOLI_SHA256[arch]:
            raise RuntimeError("The moli download doesn't match its expected checksum, so it wasn't installed")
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


def _lookup(cid: str, moli: Path, timeout: float) -> Details | None:
    url = f"https://www.google.com/maps?cid={cid}&hl=en&gl=us"
    data = None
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
    if not isinstance(data, dict) or not data.get("name"):
        return None
    category = str(data.get("category") or "").rstrip("·").strip()
    return Details(_clean(str(data.get("summary") or "")), category, str(data.get("address") or ""))


def _ttl(cid: str) -> float:
    """Seconds until a place's details are looked up again; spread over 30 days so refreshes trickle in."""
    try:
        spread = int(cid) % 30
    except ValueError:
        spread = 0
    return (DETAILS_TTL_DAYS + spread) * DAY


def fetch(cid: str, moli: Path, timeout: float = 45) -> Details | None:
    """Cached details for a place. Details are refreshed after 90–120 days; places with none are retried
    weekly. If a refresh fails, the last good details are kept."""
    now = time.time()
    hit = _cache.get(cid)
    old = None
    if hit and hit.get("v") == CACHE_VERSION:
        if "t" not in hit:                     # cached before timestamps existed: count it as fresh
            hit = {**hit, "t": now}
            _cache.set(cid, hit)
        age = now - hit["t"]
        if hit.get("miss"):
            if age < MISS_RETRY_DAYS * DAY:
                return None
        else:
            old = Details(hit.get("description", ""), hit.get("category", ""), hit.get("address", ""))
            if age < _ttl(cid):
                return old
    d = _lookup(cid, moli, timeout)
    with _stats_lock:
        _stats["ok" if d else "miss"] += 1
    if d:
        _cache.set(cid, {"v": CACHE_VERSION, "t": now, **d.__dict__})
        return d
    if old:
        # keep the last good details and try again in a week
        _cache.set(cid, {**hit, "t": now - _ttl(cid) + MISS_RETRY_DAYS * DAY})
        return old
    _cache.set(cid, {"v": CACHE_VERSION, "t": now, "miss": True})
    return None


def take_stats() -> tuple[int, int]:
    """(found, not found) for live lookups since the last call, then resets the counts."""
    with _stats_lock:
        r = (_stats["ok"], _stats["miss"])
        _stats["ok"] = _stats["miss"] = 0
    return r


def reload():
    _cache.reload()


def save():
    _cache.save()


if __name__ == "__main__":
    import sys
    m = find_moli() or install_moli(print)
    for c in sys.argv[1:]:
        print(c, fetch(c, m))
    save()
