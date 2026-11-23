"""Reverse geocoding through OpenStreetMap Nominatim, the fallback for places with no address."""
import json
import threading
import time
import urllib.parse
import urllib.request

from cache import JsonCache
from paths import CACHE_DIR

# Nominatim's policy asks for an identifying User-Agent and at most 1 request per second.
UA = "maps-notion-backup/1.0 (personal backup tool)"
_cache = JsonCache(CACHE_DIR / "geo.json")
_lock = threading.Lock()
_last = 0.0


def reverse(lat: float, lng: float) -> str:
    key = f"{lat:.6f},{lng:.6f}"
    hit = _cache.get(key)
    if hit is not None:
        return hit
    global _last
    with _lock:
        wait = 1.1 - (time.monotonic() - _last)
        if wait > 0:
            time.sleep(wait)
        _last = time.monotonic()
        url = "https://nominatim.openstreetmap.org/reverse?" + urllib.parse.urlencode(
            {"lat": lat, "lon": lng, "format": "jsonv2", "accept-language": "en", "zoom": 18})
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=20) as r:
            addr = json.load(r).get("display_name", "") or ""
    _cache.set(key, addr)
    return addr


def reload():
    _cache.reload()


def save():
    _cache.save()
