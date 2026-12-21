"""Mirror Google Maps lists into the Notion database."""
from __future__ import annotations

import datetime as dt
import fcntl
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field, fields

import config
import geocode
import maps
import place_details
from config import Config, ListEntry
from notion import Client, NotionDB, NotionError, read_prop, text
from paths import CACHE_DIR


class Cancelled(Exception):
    pass


class SyncBusy(NotionError):
    def __init__(self):
        super().__init__("Another sync is already running (maybe the automatic one); try again in a minute")


class MassMismatch(NotionError):
    """Most rows no longer match any place although the lists are still full: Google likely changed how
    places are identified. Nothing is written. `signature` lets the window confirm and go ahead once."""
    def __init__(self, rows: int, gone: int, places: int):
        self.signature = (rows, gone, places)
        super().__init__(f"{gone} of {rows} rows don't match any place in the lists, although the lists still "
                         f"have {places} places. Google may have changed its format, so nothing was changed. "
                         "If you really replaced the lists, press Sync now again to go ahead.")


@dataclass
class Plan:
    create: list[maps.Place] = field(default_factory=list)
    update: list[tuple[dict, maps.Place, dict]] = field(default_factory=list)   # page, place, changed props
    trash: list[dict] = field(default_factory=list)
    unchanged: int = 0
    trash_blocked: str = ""          # why trashing was skipped, if it was
    problems: list[str] = field(default_factory=list)   # lists that couldn't be read or looked wrong

    def summary(self) -> str:
        s = f"{len(self.create)} to add, {len(self.update)} to update, {len(self.trash)} to delete, {self.unchanged} unchanged"
        return s + (f" (deletions skipped: {self.trash_blocked})" if self.trash_blocked else "")


def tag_name(title: str) -> str:
    return title.replace(",", " ").strip()[:100] or "Untitled list"   # Notion options can't contain commas


class Syncer:
    def __init__(self, cfg: Config, log, progress, cancel: threading.Event, allow_mismatch=None):
        self.cfg, self.log, self.progress, self.cancel = cfg, log, progress, cancel
        self.allow_mismatch = allow_mismatch     # a MassMismatch.signature the user confirmed
        self.problems: list[str] = []

    def _check(self):
        if self.cancel.is_set():
            raise Cancelled()

    # --- 1. Google Maps --------------------------------------------------------------------
    def fetch_places(self, dry: bool = False) -> tuple[dict[str, maps.Place], bool]:
        """Returns the places of all lists and whether every list read cleanly. A list that comes back
        empty, or suddenly less than half its size, doesn't count as clean, so nothing is deleted
        because of it. A real shrink is accepted once a second sync sees the same count."""
        places: dict[str, maps.Place] = {}
        all_ok = True
        for i, entry in enumerate(self.cfg.lists):
            self._check()
            if i:
                time.sleep(2)      # space the requests out; Google rate-limits bursts
            self.progress(f"Reading list {i + 1} of {len(self.cfg.lists)}", -1)
            try:
                ml = maps.fetch_list(entry.url, entry.id or None)
            except Exception as e:  # noqa: BLE001 — any failure means this list is unknown
                all_ok = False
                self.problems.append(f"Couldn't read {entry.title or entry.url}: {e}")
                self.log(f"⚠ {self.problems[-1]}")
                continue
            tag = tag_name(ml.title)
            if entry.title and entry.title != tag and entry.title not in entry.old_titles:
                entry.old_titles.append(entry.title)
            entry.id, entry.title = ml.id, tag
            n = len(ml.places)
            self.log(f"“{tag}”: {n} places")
            if n == 0:
                all_ok = False
                self.problems.append(f"“{tag}” came back empty")
                self.log(f"⚠ “{tag}” came back empty, so nothing is deleted. If you emptied it on purpose, "
                         "remove it from the app instead.")
            elif entry.count and n < entry.count / 2 and entry.count - n >= 10 and n != entry.suspect_count:
                all_ok = False
                self.problems.append(f"“{tag}” went from {entry.count} to {n} places")
                self.log(f"⚠ “{tag}” went from {entry.count} to {n} places, so nothing is deleted this time. "
                         "If that's right, the next sync that sees the same count goes ahead.")
                if not dry:
                    entry.suspect_count = n
            else:
                entry.count, entry.suspect_count = n, 0
            for p in ml.places:
                if p.cid in places:
                    places[p.cid].tags.add(tag)
                    places[p.cid].note = places[p.cid].note or p.note
                else:
                    p.tags = {tag}
                    places[p.cid] = p
        return places, all_ok

    def enrich(self, places: list[maps.Place]):
        """Fill Description/Category from Google's place page and missing addresses from Nominatim."""
        moli = place_details.find_moli() if self.cfg.fetch_details else None
        place_details.reload()       # pick up what another process (the window or the timer) cached
        geocode.reload()
        place_details.take_stats()
        errors = 0
        if self.cfg.fetch_details and not moli:
            self.log("moli isn't installed, so descriptions are skipped (Settings → Install moli)")
        done = 0
        total = len(places)

        def one(p: maps.Place):
            nonlocal errors
            d = None
            if moli and not p.is_pin:
                try:
                    d = place_details.fetch(p.cid, moli)
                except Exception as e:  # noqa: BLE001 — details are optional, never fail the sync over them
                    errors += 1
                    if errors <= 3:
                        self.log(f"⚠ Couldn't read Google's page for {p.name}: {e}")
            if d:
                p.description, p.category = d.description, d.category
                p.address = p.address or d.address
                p.details_ok = True
            if not p.address and p.lat is not None:
                try:
                    p.address = geocode.reverse(p.lat, p.lng)
                except Exception as e:  # noqa: BLE001
                    self.log(f"⚠ No address for {p.name}: {e}")
            return p

        try:
            with ThreadPoolExecutor(max_workers=4) as pool:
                futs = [pool.submit(one, p) for p in places]
                for f in as_completed(futs):
                    if self.cancel.is_set():
                        for g in futs:
                            g.cancel()
                        raise Cancelled()
                    f.result()
                    done += 1
                    if done % 5 == 0 or done == total:
                        self.progress(f"Place details {done} of {total}", done / max(total, 1))
        finally:
            place_details.save()
            geocode.save()
        if errors > 3:
            self.log(f"⚠ {errors} place pages couldn't be read in all")
        ok, miss = place_details.take_stats()
        if miss:
            self.log(f"Place details: {ok} looked up, {miss} without details")
        if miss >= 5 and miss > ok:
            self.log("⚠ Most place pages gave no details. Google may have changed its pages or stopped accepting "
                     "the consent cookie, so Description and Category won't update until the app is fixed.")

    # --- 2. compare ----------------------------------------------------------------------
    def props_for(self, db: NotionDB, p: maps.Place, keep_tags: set[str]) -> dict:
        props = {
            db.title_prop: {"title": text(p.name)},
            "Note": {"rich_text": text(p.note)},
            "Address": {"rich_text": text(p.address)},
            "Link": {"url": p.link},
            "Tags": {"multi_select": [{"name": t} for t in sorted(p.tags | keep_tags)]},
        }
        if p.details_ok:
            props["Description"] = {"rich_text": text(p.description)}
            props["Category"] = {"rich_text": text(p.category)}
        return props

    def plan(self, db: NotionDB, places: dict[str, maps.Place], lists_ok: bool) -> Plan:
        self.progress("Reading the Notion database", -1)
        pages = db.all_pages()
        synced_tags = {e.title for e in self.cfg.lists if e.title}
        for e in self.cfg.lists:
            synced_tags.update(e.old_titles)
        synced_tags.update(self.cfg.removed_tags)
        plan = Plan()
        by_cid: dict[str, dict] = {}
        for page in pages:
            cid = maps.key_from_link(read_prop(page, "Link") or "")
            if not cid:
                continue          # rows the user made by hand are never touched
            if cid in by_cid:     # duplicate row for the same place: keep the first, remove the rest
                plan.trash.append(page)
                continue
            by_cid[cid] = page
        for cid, p in places.items():
            page = by_cid.get(cid)
            if not page:
                plan.create.append(p)
                continue
            keep = (read_prop(page, "Tags") or set()) - synced_tags
            want = self.props_for(db, p, keep)
            changed = {k: v for k, v in want.items() if not _same(page, k, v)}
            if changed:
                plan.update.append((page, p, changed))
            else:
                plan.unchanged += 1
        gone = [pg for cid, pg in by_cid.items() if cid not in places]
        rows = len(by_cid)
        if rows >= 20 and len(gone) > rows / 2 and len(places) > rows / 2:
            err = MassMismatch(rows, len(gone), len(places))
            if err.signature != self.allow_mismatch:
                raise err
        for page in gone:
            tags = read_prop(page, "Tags") or set()
            if tags - synced_tags:
                # Still tagged with something outside the synced lists: just drop the synced tags.
                plan.update.append((page, None, {"Tags": {"multi_select": [{"name": t} for t in sorted(tags - synced_tags)]}}))
            else:
                plan.trash.append(page)
        plan.problems = list(self.problems)
        if not lists_ok and plan.trash:
            plan.trash_blocked = "a list couldn't be read or looked wrong"
            plan.trash = []
        elif places == {} and plan.trash:
            plan.trash_blocked = "the lists came back empty"
            plan.trash = []
        return plan

    # --- 3. apply ------------------------------------------------------------------------
    def apply(self, db: NotionDB, plan: Plan):
        """Writes the plan with 3 requests in flight. The client's limiter keeps the total at Notion's
        3 requests per second; one at a time, each request's round trip would cap it near 1.5–2."""
        title = lambda pg: read_prop(pg, db.title_prop)  # noqa: E731
        jobs = ([("Adding", p.name, lambda p=p: db.create(self.props_for(db, p, set()))) for p in plan.create] +
                [("Updating", title(pg), lambda pg=pg, pr=pr: db.update(pg, pr)) for pg, _p, pr in plan.update] +
                [("Deleting", title(pg), lambda pg=pg: self._trash(db, pg)) for pg in plan.trash])
        total, done, failed = len(jobs), 0, []

        def run(job):
            if self.cancel.is_set():
                raise Cancelled()
            job()

        with ThreadPoolExecutor(max_workers=3) as pool:
            futs = {pool.submit(run, job): (what, name) for what, name, job in jobs}
            try:
                for f in as_completed(futs):
                    what, name = futs[f]
                    try:
                        f.result()
                    except NotionError as e:
                        # One bad row shouldn't stop the rest; too many in a row means something bigger.
                        failed.append(e)
                        self.log(f"⚠ {what} “{name}” failed: {e}")
                        if len(failed) >= 10:
                            raise NotionError(f"Stopped after 10 failed writes. Last: {e}") from e
                    done += 1
                    self.progress(f"{what} ({done} of {total})", done / max(total, 1))
            except BaseException:
                self.cancel.set()                # stop the queued writes, then let running ones finish
                for f in futs:
                    f.cancel()
                raise
        if failed:
            raise NotionError(f"{len(failed)} of {total} writes failed (the rest were saved); "
                              f"they're tried again next sync. First: {failed[0]}")

    def _trash(self, db: NotionDB, page: dict):
        db.trash(page)
        self.log(f"Deleted “{read_prop(page, db.title_prop)}”")

    # --- entry point ---------------------------------------------------------------------
    def run(self, dry: bool) -> Plan:
        # One sync at a time across processes (the window and the automatic run), so rows aren't created twice.
        with open(CACHE_DIR / "sync.lock", "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise SyncBusy() from None
            return self._run(dry)

    def _run(self, dry: bool) -> Plan:
        if not self.cfg.lists:
            raise NotionError("Add at least one Google Maps list first")
        token = self.cfg.get_token()
        if not token or not self.cfg.database:
            raise NotionError("Set the Notion token and database link first")
        db = NotionDB(Client(token), self.cfg.database)
        name = db.connect()
        self.log(f"Connected to “{name}”")
        if not dry:
            db.ensure_schema(self.log)
        else:
            db.title_prop = next(n for n, p in db.schema().items() if p["type"] == "title")
        places, ok = self.fetch_places(dry)
        self._check()
        self.enrich(list(places.values()))
        plan = self.plan(db, places, ok)
        self.log(("Dry run: " if dry else "") + plan.summary())
        for page in plan.trash[:50]:
            self.log(f"  − {read_prop(page, db.title_prop)}")
        cleared: set[str] = set()
        try:
            if not dry:
                self.apply(db, plan)
                now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
                for e in self.cfg.lists:
                    e.last_synced = now
                if ok:
                    self.cfg.last_sync_ok = time.time()
                if ok and not plan.trash_blocked:
                    cleared = set(self.cfg.removed_tags)
                    self.cfg.removed_tags = []     # otherwise keep them, so the next sync still cleans up
                self.log("Sync finished")
        finally:
            self._save_state(cleared)
        return plan

    def _save_state(self, cleared: set[str]):
        """Writes back only what the sync owns (list details, last sync time, cleaned-up tags), so settings
        changed in the meantime by the window or the timer aren't overwritten."""
        mine = {e.url: e for e in self.cfg.lists}

        def merge(c: Config):
            for e in c.lists:
                m = mine.get(e.url)
                if m:
                    for f in fields(ListEntry):
                        setattr(e, f.name, getattr(m, f.name))
            c.last_sync_ok = max(c.last_sync_ok, self.cfg.last_sync_ok)
            c.removed_tags = [t for t in c.removed_tags if t not in cleared]

        config.edit(merge)


def _same(page: dict, name: str, want: dict) -> bool:
    cur = read_prop(page, name)
    kind, val = next(iter(want.items()))
    if kind in ("title", "rich_text"):
        return (cur or "") == "".join(t["text"]["content"] for t in val)
    if kind == "url":
        return (cur or "") == (val or "")
    if kind == "multi_select":
        return (cur or set()) == {o["name"] for o in val}
    return False
