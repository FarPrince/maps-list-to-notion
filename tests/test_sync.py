"""Offline tests for the mirror logic and the database guard (no network)."""
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import maps  # noqa: E402
from config import Config, ListEntry  # noqa: E402
from notion import NotionDB, NotionError, text  # noqa: E402
from sync import Syncer  # noqa: E402

DS = "11111111-1111-1111-1111-111111111111"
DB = "22222222-2222-2222-2222-222222222222"


def page(pid, name, cid=None, tags=(), parent_ds=DS, note=""):
    props = {
        "Name": {"type": "title", "title": [{"plain_text": name}]},
        "Note": {"type": "rich_text", "rich_text": [{"plain_text": note}] if note else []},
        "Address": {"type": "rich_text", "rich_text": []},
        "Link": {"type": "url", "url": f"https://www.google.com/maps?cid={cid}" if cid else None},
        "Tags": {"type": "multi_select", "multi_select": [{"name": t} for t in tags]},
    }
    return {"id": pid, "parent": {"type": "data_source_id", "data_source_id": parent_ds, "database_id": DB},
            "properties": props}


class FakeDB(NotionDB):
    def __init__(self, pages):
        self.database_id, self.data_source_id, self.title_prop = DB, DS, "Name"
        self.pages = pages
        self.calls = []

    def all_pages(self):
        return self.pages

    def create(self, props):
        self.calls.append(("create", props[self.title_prop]["title"][0]["text"]["content"]))

    def update(self, pg, props):
        self._own(pg)
        self.calls.append(("update", pg["id"], sorted(props)))

    def trash(self, pg):
        self._own(pg)
        self.calls.append(("trash", pg["id"]))


def place(cid, name, tags, note=""):
    return maps.Place(cid=cid, name=name, note=note, address="", lat=None, lng=None, tags=set(tags))


class MirrorTest(unittest.TestCase):
    def setUp(self):
        cfg = Config(lists=[ListEntry(url="x", title="Want to go"), ListEntry(url="y", title="Food")])
        self.s = Syncer(cfg, log=lambda m: None, progress=lambda m, f: None, cancel=threading.Event())

    def test_plan(self):
        db = FakeDB([
            page("keep", "Tre", "1", ["Want to go"]),
            page("chg", "Old name", "2", ["Want to go"]),
            page("gone", "Removed", "3", ["Want to go"]),
            page("mine", "Removed but hand-tagged", "4", ["Want to go", "Favourites"]),
            page("manual", "Hand-made row"),
            page("dup", "Tre again", "1", ["Want to go"]),
        ])
        places = {"1": place("1", "Tre", ["Want to go"]),
                  "2": place("2", "New name", ["Want to go", "Food"]),
                  "5": place("5", "Brand new", ["Food"])}
        plan = self.s.plan(db, places, lists_ok=True)
        self.assertEqual([p.name for p in plan.create], ["Brand new"])
        self.assertEqual(plan.unchanged, 1)
        upd = {pg["id"]: props for pg, _p, props in plan.update}
        self.assertIn("Name", upd["chg"])
        self.assertEqual(upd["mine"], {"Tags": {"multi_select": [{"name": "Favourites"}]}})
        self.assertEqual(sorted(p["id"] for p in plan.trash), ["dup", "gone"])
        self.s.apply(db, plan)
        self.assertNotIn("manual", str(db.calls))

    def test_no_trash_when_a_list_failed(self):
        db = FakeDB([page("gone", "Removed", "3", ["Want to go"])])
        plan = self.s.plan(db, {"1": place("1", "Tre", ["Want to go"])}, lists_ok=False)
        self.assertEqual(plan.trash, [])
        self.assertTrue(plan.trash_blocked)

    def test_no_trash_when_lists_empty(self):
        db = FakeDB([page("gone", "Removed", "3", ["Want to go"])])
        plan = self.s.plan(db, {}, lists_ok=True)
        self.assertEqual(plan.trash, [])

    def test_removed_list_is_cleaned_up(self):
        self.s.cfg.removed_tags = ["Old list"]
        db = FakeDB([page("only-old", "Only in old", "7", ["Old list"]),
                     page("both", "Tre", "1", ["Old list", "Want to go"])])
        plan = self.s.plan(db, {"1": place("1", "Tre", ["Want to go"])}, lists_ok=True)
        self.assertEqual([p["id"] for p in plan.trash], ["only-old"])
        upd = {pg["id"]: props for pg, _p, props in plan.update}
        self.assertEqual(upd["both"]["Tags"], {"multi_select": [{"name": "Want to go"}]})

    def test_guard_refuses_foreign_page(self):
        db = FakeDB([])
        foreign = page("x", "Elsewhere", "9", parent_ds="33333333-3333-3333-3333-333333333333")
        with self.assertRaises(NotionError):
            db.trash(foreign)
        with self.assertRaises(NotionError):
            db.update({"id": "y", "parent": {"type": "page_id", "page_id": DB}}, {})

    def test_text_truncates(self):
        self.assertEqual(len(text("a" * 5000)[0]["text"]["content"]), 2000)
        self.assertEqual(text(""), [])


if __name__ == "__main__":
    unittest.main()
