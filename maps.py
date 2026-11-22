"""Fetch the places in a shared Google Maps list.

Uses the unofficial endpoint the Maps web client calls for a shared list. No login is needed,
but the list must be shared (anyone with the link).
"""
from __future__ import annotations

import json
import re
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
LIST_URL = ("https://www.google.com/maps/preview/entitylist/getlist?authuser=0&hl=en&gl=us"
            "&pb=!1m4!1s{id}!2e1!3m1!1e1!2e2!3e2!4i{limit}!16b1")
LIMIT = 5000


class MapsError(Exception):
    pass


@dataclass
class Place:
    cid: str              # unsigned decimal CID, the stable key
    name: str
    note: str
    address: str
    lat: float | None
    lng: float | None
    tags: set[str] = field(default_factory=set)
    description: str = ""
    category: str = ""
    details_ok: bool = False      # True once Google's place page was read (Description/Category valid)

    @property
    def link(self) -> str:
        return f"https://www.google.com/maps?cid={self.cid}"


@dataclass
class MapsList:
    id: str
    title: str
    url: str
    places: list[Place]


def _get(url: str, timeout: float = 30) -> tuple[str, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.geturl(), r.read().decode("utf-8", "replace")


def resolve_list_id(link: str) -> str:
    """Accepts a maps.app.goo.gl short link, a /placelists/list/<id> URL, a data=...!2s<id> URL or a bare id."""
    link = link.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{20,}", link):
        return link
    m = re.search(r"/placelists/list/([A-Za-z0-9_-]+)", link)
    if m:
        return m.group(1)
    final = link
    if "goo.gl" in urllib.parse.urlsplit(link).netloc:
        # Follow the redirect without downloading the (large) Maps page.
        req = urllib.request.Request(link, headers={"User-Agent": UA}, method="HEAD")
        with urllib.request.urlopen(req, timeout=30) as r:
            final = r.geturl()
    final = urllib.parse.unquote(final)
    m = re.search(r"/placelists/list/([A-Za-z0-9_-]+)", final) or re.search(r"!2s([A-Za-z0-9_-]{20,})!", final)
    if not m:
        raise MapsError(f"Not a Google Maps list link: {link}")
    return m.group(1)


def _cid(fid_pair) -> str | None:
    try:
        return str(int(fid_pair[1]) & 0xFFFFFFFFFFFFFFFF)
    except (TypeError, ValueError, IndexError):
        return None


def _at(seq, *path, default=None):
    for i in path:
        try:
            seq = seq[i]
        except (IndexError, TypeError, KeyError):
            return default
    return default if seq is None else seq


def fetch_list(link: str) -> MapsList:
    list_id = resolve_list_id(link)
    _, body = _get(LIST_URL.format(id=urllib.parse.quote(list_id), limit=LIMIT))
    body = body.lstrip()
    if body.startswith(")]}'"):
        body = body[4:]
    try:
        d = json.loads(body)
        meta = d[0]
    except (ValueError, IndexError, TypeError) as e:
        raise MapsError(f"Unexpected response for list {list_id} (is it shared?)") from e
    if not isinstance(meta, list) or len(meta) < 5:
        raise MapsError(f"List {list_id} not found or not shared")
    title = _at(meta, 4, default="") or "Untitled list"
    places: list[Place] = []
    for it in _at(meta, 8, default=[]) or []:
        cid = _cid(_at(it, 1, 6))
        name = _at(it, 2, default="")
        if not cid or not name:
            continue
        places.append(Place(
            cid=cid, name=name,
            note=_at(it, 3, default="") or "",
            address=_at(it, 1, 4, default="") or "",
            lat=_at(it, 1, 5, 2), lng=_at(it, 1, 5, 3),
            tags={title},
        ))
    return MapsList(id=list_id, title=title, url=link, places=places)


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        ml = fetch_list(arg)
        print(f"# {ml.title} ({len(ml.places)} places)")
        for p in ml.places:
            print(f"{p.name}\t{p.address}\t{p.note}\t{p.link}")
