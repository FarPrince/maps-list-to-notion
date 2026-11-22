"""Mirror Google Maps lists into the Notion database."""
from __future__ import annotations

import datetime as dt
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

import geocode
import maps
import place_details
from config import Config
from notion import Client, NotionDB, NotionError, read_prop, text


class Cancelled(Exception):
    pass


@dataclass
class Plan:
    create: list[maps.Place] = field(default_factory=list)
    update: list[tuple[dict, maps.Place, dict]] = field(default_factory=list)   # page, place, changed props
    trash: list[dict] = field(default_factory=list)
    unchanged: int = 0
    trash_blocked: str = ""          # why trashing was skipped, if it was

    def summary(self) -> str:
        s = f"{len(self.create)} to add, {len(self.update)} to update, {len(self.trash)} to delete, {self.unchanged} unchanged"
        return s + (f" (deletions skipped: {self.trash_blocked})" if self.trash_blocked else "")


def tag_name(title: str) -> str:
    return title.replace(",", " ").strip()[:100] or "Untitled list"   # Notion options can't contain commas


class Syncer:
    def __init__(self, cfg: Config, log, progress, cancel: threading.Event):
        self.cfg, self.log, self.progress, self.cancel = cfg, log, progress, cancel

    def _check(self):
        if self.cancel.is_set():
            raise Cancelled()

    # --- 1. Google Maps --------------------------------------------------------------------
    def fetch_places(self) -> tuple[dict[str, maps.Place], bool]:
        places: dict[str, maps.Place] = {}
        all_ok = True
        for i, entry in enumerate(self.cfg.lists):
            self._check()
            self.progress(f"Reading list {i + 1} of {len(self.cfg.lists)}", -1)
            try:
                ml = maps.fetch_list(entry.url)
            except Exception as e:  # noqa: BLE001 — any failure means this list is unknown
                all_ok = False
                self.log(f"⚠ Couldn't read {entry.title or entry.url}: {e}")
                continue
            tag = tag_name(ml.title)
            if entry.title and entry.title != tag and entry.title not in entry.old_titles:
                entry.old_titles.append(entry.title)
            entry.id, entry.title, entry.count = ml.id, tag, len(ml.places)
            self.log(f"“{tag}”: {len(ml.places)} places")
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
        if self.cfg.fetch_details and not moli:
            self.log("moli isn't installed, so descriptions are skipped (Settings → Install moli)")
        done = 0
        total = len(places)

        def one(p: maps.Place):
            if moli:
                d = place_details.fetch(p.cid, moli)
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
            link = read_prop(page, "Link") or ""
            cid = link.split("cid=")[-1] if "cid=" in link else ""
            if not cid:
                continue          # rows the user made by hand are never touched
            if cid in by_cid:     # duplicate row for the same place: keep the first, remove the rest
                if cid in places:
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
        for page in gone:
            tags = read_prop(page, "Tags") or set()
            if tags - synced_tags:
                # Still tagged with something outside the synced lists: just drop the synced tags.
                plan.update.append((page, None, {"Tags": {"multi_select": [{"name": t} for t in sorted(tags - synced_tags)]}}))
            else:
                plan.trash.append(page)
        if not lists_ok and plan.trash:
            plan.trash_blocked = "a list couldn't be read"
            plan.trash = []
        elif places == {} and plan.trash:
            plan.trash_blocked = "the lists came back empty"
            plan.trash = []
        return plan

    # --- 3. apply ------------------------------------------------------------------------
    def apply(self, db: NotionDB, plan: Plan):
        total = len(plan.create) + len(plan.update) + len(plan.trash)
        done = 0

        def tick(what):
            nonlocal done
            done += 1
            self.progress(f"{what} ({done} of {total})", done / max(total, 1))

        for p in plan.create:
            self._check()
            db.create(self.props_for(db, p, set()))
            tick("Adding")
        for page, _p, props in plan.update:
            self._check()
            db.update(page, props)
            tick("Updating")
        for page in plan.trash:
            self._check()
            db.trash(page)
            self.log(f"Deleted “{read_prop(page, db.title_prop)}”")
            tick("Deleting")

    # --- entry point ---------------------------------------------------------------------
    def run(self, dry: bool) -> Plan:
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
        places, ok = self.fetch_places()
        self._check()
        self.enrich(list(places.values()))
        plan = self.plan(db, places, ok)
        self.log(("Dry run: " if dry else "") + plan.summary())
        for page in plan.trash[:50]:
            self.log(f"  − {read_prop(page, db.title_prop)}")
        if not dry:
            self.apply(db, plan)
            now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
            for e in self.cfg.lists:
                e.last_synced = now
            self.cfg.removed_tags = []
            self.log("Sync finished")
        self.cfg.save()
        return plan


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
