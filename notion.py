"""A minimal Notion API client (API version 2025-09-03, data sources), locked to one database.

Every write goes through `NotionDB`, which only creates pages in its own data source and refuses to
change or trash a page whose parent is anything else.
"""
from __future__ import annotations

import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.request

API = "https://api.notion.com/v1"
VERSION = "2025-09-03"
TEXT_LIMIT = 2000


class NotionError(Exception):
    pass


class NotionAmbiguous(NotionError):
    """The request may or may not have been carried out."""


def parse_database_id(link: str) -> str:
    """Accepts a database URL (…/Title-<32 hex>?v=…) or a bare id with or without dashes."""
    path = link.strip().split("?")[0]
    m = re.findall(r"[0-9a-fA-F]{32}|[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}", path)
    if not m:
        raise NotionError("Couldn't find a database ID in that link")
    h = m[-1].replace("-", "").lower()
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"


def _norm(i: str) -> str:
    return i.replace("-", "").lower()


class Client:
    def __init__(self, token: str):
        self.token = token.strip()
        self._lock = threading.Lock()
        self._last = 0.0

    def request(self, method: str, path: str, body: dict | None = None, retry_unsafe: bool = True) -> dict:
        """Retries rate limits, server errors and network drops. With retry_unsafe=False (page creates) only
        429s are retried: a 5xx or dropped connection may come after Notion did the work, so the caller
        gets NotionAmbiguous and checks before trying again."""
        data = json.dumps(body).encode() if body is not None else None
        for attempt in range(6):
            with self._lock:  # ~3 requests per second, Notion's average limit
                wait = 0.34 - (time.monotonic() - self._last)
                if wait > 0:
                    time.sleep(wait)
                self._last = time.monotonic()
            req = urllib.request.Request(API + path, data=data, method=method, headers={
                "Authorization": f"Bearer {self.token}",
                "Notion-Version": VERSION,
                "Content-Type": "application/json",
            })
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                # 429 (rate limit) and 409 (conflicting edit) mean nothing was done, so they're always safe to retry
                transient = e.code in (409, 429, 500, 502, 503, 504)
                safe = e.code in (409, 429)
                if transient and attempt < 5 and (safe or retry_unsafe):
                    try:
                        delay = float(e.headers.get("Retry-After") or 2 ** attempt)
                    except ValueError:
                        delay = 2 ** attempt
                    time.sleep(min(delay, 60))
                    continue
                if transient and not safe and not retry_unsafe:
                    raise NotionAmbiguous(f"Notion error {e.code}") from e
                try:
                    msg = json.load(e).get("message", "")
                except (ValueError, OSError, http.client.HTTPException):
                    msg = ""
                if e.code == 401:
                    raise NotionError("Notion rejected the token (401). Check the integration secret.") from e
                if e.code == 404:
                    raise NotionError("Notion can't see that database (404). Share it with the integration: "
                                      "database ⋯ menu → Connections → add your integration.") from e
                raise NotionError(f"Notion error {e.code}: {msg}") from e
            except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException) as e:
                # URLError covers failed connects; the others are drops and timeouts while reading the reply.
                reason = getattr(e, "reason", None) or e
                if not retry_unsafe:
                    raise NotionAmbiguous(f"Couldn't reach Notion: {reason}") from e
                if attempt < 5:
                    time.sleep(2 ** attempt)
                    continue
                raise NotionError(f"Couldn't reach Notion: {reason}") from e
        raise NotionError("Notion kept rate-limiting; try again later")


# Properties the app manages besides the title. Types are fixed; the app never changes an existing one.
MANAGED = {
    "Note": "rich_text",
    "Description": "rich_text",
    "Category": "rich_text",
    "Address": "rich_text",
    "Link": "url",
    "Tags": "multi_select",
}


class NotionDB:
    def __init__(self, client: Client, database_link: str):
        self.c = client
        self.database_id = parse_database_id(database_link)
        self.data_source_id: str | None = None
        self.title_prop = "Name"
        self.title = ""

    # --- setup ---------------------------------------------------------------------------
    def connect(self) -> str:
        db = self.c.request("GET", f"/databases/{self.database_id}")
        sources = db.get("data_sources") or []
        if not sources:
            raise NotionError("That database has no data source")
        if len(sources) > 1:
            raise NotionError("That database has several data sources; use one with a single source")
        self.data_source_id = sources[0]["id"]
        self.title = "".join(t.get("plain_text", "") for t in db.get("title", [])) or "Untitled"
        return self.title

    def schema(self) -> dict:
        return self.c.request("GET", f"/data_sources/{self.data_source_id}")["properties"]

    def ensure_schema(self, log=lambda m: None) -> None:
        """Add missing managed columns. Never renames, retypes or deletes anything."""
        props = self.schema()
        self.title_prop = next(n for n, p in props.items() if p["type"] == "title")
        wrong = [f"“{n}” is {props[n]['type']}, expected {t}" for n, t in MANAGED.items()
                 if n in props and props[n]["type"] != t]
        if wrong:
            raise NotionError("Fix these columns in Notion (or rename them): " + "; ".join(wrong))
        missing = {n: {t: {}} for n, t in MANAGED.items() if n not in props}
        if missing:
            self.c.request("PATCH", f"/data_sources/{self.data_source_id}", {"properties": missing})
            log("Added columns: " + ", ".join(missing))

    # --- reading -------------------------------------------------------------------------
    def all_pages(self) -> list[dict]:
        pages, cursor = [], None
        while True:
            body = {"page_size": 100}
            if cursor:
                body["start_cursor"] = cursor
            r = self.c.request("POST", f"/data_sources/{self.data_source_id}/query", body)
            pages += r["results"]
            if not r.get("has_more"):
                return pages
            cursor = r["next_cursor"]

    # --- writing (guarded) ---------------------------------------------------------------
    def _own(self, page: dict) -> None:
        parent = page.get("parent", {})
        ds = parent.get("data_source_id")
        db = parent.get("database_id")
        if not ((ds and _norm(ds) == _norm(self.data_source_id)) or
                (db and _norm(db) == _norm(self.database_id) and not ds)):
            raise NotionError(f"Refusing to touch page {page.get('id')}: it isn't in the backup database")

    def create(self, properties: dict) -> dict:
        """Creates a page. If the reply is lost, it looks for the page by its Link before trying again,
        so a flaky connection doesn't leave duplicate rows."""
        body = {"parent": {"type": "data_source_id", "data_source_id": self.data_source_id},
                "properties": properties}
        link = (properties.get("Link") or {}).get("url")
        for attempt in range(3):
            try:
                return self.c.request("POST", "/pages", body, retry_unsafe=False)
            except NotionAmbiguous:
                if attempt == 2 or not link:
                    raise
                time.sleep(3 * (attempt + 1))
                found = self.c.request("POST", f"/data_sources/{self.data_source_id}/query", {
                    "filter": {"property": "Link", "url": {"equals": link}}, "page_size": 1})["results"]
                if found:
                    return found[0]
        raise NotionError("unreachable")

    def update(self, page: dict, properties: dict) -> dict:
        self._own(page)
        return self.c.request("PATCH", f"/pages/{page['id']}", {"properties": properties})

    def trash(self, page: dict) -> dict:
        self._own(page)
        return self.c.request("PATCH", f"/pages/{page['id']}", {"in_trash": True})


# --- property helpers ---------------------------------------------------------------------
def text(value: str) -> list:
    value = (value or "")[:TEXT_LIMIT]
    return [{"type": "text", "text": {"content": value}}] if value else []


def read_prop(page: dict, name: str):
    p = page.get("properties", {}).get(name)
    if not p:
        return None
    t = p["type"]
    if t in ("title", "rich_text"):
        return "".join(x.get("plain_text", "") for x in p[t])
    if t == "url":
        return p["url"] or ""
    if t == "multi_select":
        return {o["name"] for o in p["multi_select"]}
    return None
