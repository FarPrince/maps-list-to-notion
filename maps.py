"""Fetch the places in a shared Google Maps list.

Uses the unofficial endpoint the Maps web client calls for a shared list. No login is needed,
but the list must be shared (anyone with the link).
"""
from __future__ import annotations

import http.client
import json
import socket
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
LIST_URL = ("https://www.google.com/maps/preview/entitylist/getlist?authuser=0&hl=en&gl=us"
            "&pb=!1m4!1s{id}!2e1!3m1!1e1!2e2!3e2!4i{limit}!16b1")
LIMIT = 5000
CONSENT_COOKIE = "SOCS=CAESEwgDEgk0ODE3Nzk3MjQaAmVuIAEaBgiA_LyaBg"   # same "accepted" cookie place_details uses
RETRY_WAITS = (5, 15, 40)     # seconds to wait after a 429/503 before trying again


class MapsError(Exception):
    pass


@dataclass
class Place:
    cid: str              # unsigned decimal CID, the stable key; "pin:<lat>,<lng>" for a dropped pin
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
    def is_pin(self) -> bool:
        return self.cid.startswith("pin:")

    @property
    def link(self) -> str:
        if self.is_pin:
            return f"https://www.google.com/maps?q={self.cid[4:]}"
        return f"https://www.google.com/maps?cid={self.cid}"


def key_from_link(link: str) -> str:
    """The place key a row's Link stands for (see Place.link), or "" for links the app didn't write."""
    m = re.search(r"maps\?cid=(\d+)$", link or "")
    if m:
        return m.group(1)
    m = re.search(r"maps\?q=(-?[\d.]+,-?[\d.]+)$", link or "")
    return f"pin:{m.group(1)}" if m else ""


@dataclass
class MapsList:
    id: str
    title: str
    url: str
    places: list[Place]


class _IPv4Connection(http.client.HTTPSConnection):
    """HTTPS over IPv4 only. Google sometimes blocks a whole IPv6 range ("unusual traffic", HTTP 429)
    while IPv4 from the same machine works fine."""

    def connect(self):
        last = OSError("no IPv4 address")
        for *_, addr in socket.getaddrinfo(self.host, self.port, socket.AF_INET, socket.SOCK_STREAM):
            try:
                sock = socket.create_connection(addr, self.timeout, self.source_address)
            except OSError as e:
                last = e
                continue
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
            return
        raise last


class _IPv4Handler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_IPv4Connection, req)


_ipv4_opener = urllib.request.build_opener(_IPv4Handler)


def _get(url: str, timeout: float = 30) -> tuple[str, str]:
    """GET with browser-like headers. Google answers 429 when it thinks traffic is automated or too
    frequent, so those (and 503) are retried a few times, honouring Retry-After."""
    headers = {
        "User-Agent": UA,
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.google.com/maps",
        "Cookie": CONSENT_COOKIE,
    }
    open_url = urllib.request.urlopen
    for attempt in range(len(RETRY_WAITS) + 1):
        req = urllib.request.Request(url, headers=headers)
        try:
            with open_url(req, timeout=timeout) as r:
                return r.geturl(), r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 429 and open_url is urllib.request.urlopen:
                open_url = _ipv4_opener.open      # maybe only our IPv6 range is blocked: retry over IPv4
                continue
            if e.code not in (429, 503) or attempt == len(RETRY_WAITS):
                if e.code == 429:
                    raise MapsError("Google is rate-limiting this connection (HTTP 429). "
                                    "Wait a while, or try another network, then sync again.") from e
                raise
            try:
                wait = min(float(e.headers.get("Retry-After", "")), 120)
            except ValueError:
                wait = RETRY_WAITS[attempt]
            time.sleep(max(wait, RETRY_WAITS[attempt]))
    raise MapsError("unreachable")


def resolve_list_id(link: str) -> str:
    """Accepts a maps.app.goo.gl short link, a /placelists/list/<id> URL, a data=...!2s<id> URL or a bare id."""
    link = link.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{20,}", link):
        return link
    m = re.search(r"/placelists/list/([A-Za-z0-9_-]+)", link)
    if m:
        return m.group(1)
    final = link
    parts = urllib.parse.urlsplit(link)
    host = (parts.hostname or "").lower()
    if parts.scheme in ("http", "https") and (host == "goo.gl" or host.endswith(".goo.gl")):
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


def fetch_list(link: str, list_id: str | None = None) -> MapsList:
    """Pass the list id when it's known, to skip resolving the share link again."""
    list_id = list_id or resolve_list_id(link)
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
    items = _at(meta, 8, default=[]) or []
    if len(items) >= LIMIT:
        # The reply may be cut off; treat the list as unreadable so its missing places aren't deleted.
        raise MapsError(f"“{title}” has {LIMIT} or more places, more than the app can read at once")
    places: list[Place] = []
    for it in items:
        cid = _cid(_at(it, 1, 6))
        name = _at(it, 2, default="")
        lat, lng = _at(it, 1, 5, 2), _at(it, 1, 5, 3)
        if not cid and isinstance(lat, (int, float)) and isinstance(lng, (int, float)):
            # A dropped pin: a spot on the map with no Google place, so it's keyed by its coordinates.
            cid = f"pin:{lat:.6f},{lng:.6f}"
            name = name or f"{lat:.6f}, {lng:.6f}"
        if not cid or not name:
            continue
        places.append(Place(
            cid=cid, name=name,
            note=_at(it, 3, default="") or "",
            address=_at(it, 1, 4, default="") or "",
            lat=lat, lng=lng,
            tags={title},
        ))
    return MapsList(id=list_id, title=title, url=link, places=places)


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        ml = fetch_list(arg)
        print(f"# {ml.title} ({len(ml.places)} places)")
        for p in ml.places:
            print(f"{p.name}\t{p.address}\t{p.note}\t{p.link}")
