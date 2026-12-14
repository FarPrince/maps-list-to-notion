"""Offline tests for the mirror logic and the database guard (no network)."""
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
import geocode  # noqa: E402
import maps  # noqa: E402
import place_details  # noqa: E402
import schedule  # noqa: E402
import sync  # noqa: E402
from cache import JsonCache  # noqa: E402
from config import Config, ListEntry  # noqa: E402
from notion import NotionAmbiguous, NotionDB, NotionError, text  # noqa: E402
from sync import Syncer  # noqa: E402

_TMP = tempfile.TemporaryDirectory()


def setUpModule():
    # the sync lock lives in a temp dir, so tests don't wait for (or block) a real sync running on this machine
    # and the config and caches too, so tests never touch the real ones
    tmp = Path(_TMP.name)
    for target, name, value in [(sync, "CACHE_DIR", tmp), (config, "PATH", tmp / "config.json"),
                                (config, "LOCK", tmp / "config.lock"),
                                (place_details, "_cache", JsonCache(tmp / "places.json")),
                                (geocode, "_cache", JsonCache(tmp / "geo.json"))]:
        patcher = mock.patch.object(target, name, value)
        patcher.start()
        unittest.addModuleCleanup(patcher.stop)
    unittest.addModuleCleanup(_TMP.cleanup)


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

    def connect(self):
        return "Test"

    def ensure_schema(self, log=None):
        pass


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

    def test_duplicates_of_a_removed_place_go_too(self):
        db = FakeDB([page("a", "Gone", "3", ["Want to go"]), page("b", "Gone again", "3", ["Want to go"])])
        plan = self.s.plan(db, {"1": place("1", "Tre", ["Want to go"])}, lists_ok=True)
        self.assertEqual(sorted(p["id"] for p in plan.trash), ["a", "b"])

    def test_mass_mismatch_stops_until_confirmed(self):
        # Google changed its ids: the lists are as full as ever but no row matches any more
        db = FakeDB([page(f"r{i}", f"P{i}", str(i), ["Want to go"]) for i in range(30)])
        places = {f"new{i}": place(f"new{i}", f"P{i}", ["Want to go"]) for i in range(30)}
        with self.assertRaises(sync.MassMismatch) as cm:
            self.s.plan(db, places, lists_ok=True)
        self.s.allow_mismatch = cm.exception.signature
        self.assertEqual(len(self.s.plan(db, places, lists_ok=True).trash), 30)
        # emptying most of a list is not a mismatch
        self.s.allow_mismatch = None
        self.assertEqual(len(self.s.plan(db, dict(list(places.items())[:3]), lists_ok=True).trash), 30)

    def test_one_failed_write_does_not_stop_the_rest(self):
        db = FakeDB([page("bad", "Bad", "3", ["Want to go"]), page("ok", "Fine", "4", ["Want to go"])])
        real = db.trash

        def trash(pg):
            if pg["id"] == "bad":
                raise NotionError("Notion error 400: nope")
            real(pg)

        db.trash = trash
        plan = self.s.plan(db, {}, lists_ok=True)
        plan.trash = list(db.pages)
        with self.assertRaises(NotionError):
            self.s.apply(db, plan)
        self.assertIn(("trash", "ok"), db.calls)

    def test_text_truncates(self):
        self.assertEqual(len(text("a" * 5000)[0]["text"]["content"]), 2000)
        self.assertEqual(text(""), [])


def mlist(title, places):
    return maps.MapsList(id=title, title=title, url=title, places=places)


class ListGuardTest(unittest.TestCase):
    def syncer(self, *entries):
        cfg = Config(database=DB, lists=list(entries), fetch_details=False)
        cfg.save = lambda: None                 # never touch the real config
        cfg.get_token = lambda: "token"
        return Syncer(cfg, log=lambda m: None, progress=lambda m, f: None, cancel=threading.Event())

    def test_empty_list_blocks_deletes(self):
        s = self.syncer(ListEntry(url="a", title="A", count=3), ListEntry(url="b", title="B", count=1))
        lists = {"a": mlist("A", []), "b": mlist("B", [place("1", "x", ["B"])])}
        with mock.patch.object(maps, "fetch_list", lambda url, i=None: lists[url]):
            _, ok = s.fetch_places()
        self.assertFalse(ok)

    def test_big_shrink_needs_a_second_sync(self):
        e = ListEntry(url="a", title="A", count=40)
        s = self.syncer(e)
        small = mlist("A", [place(str(i), "x", ["A"]) for i in range(5)])
        with mock.patch.object(maps, "fetch_list", lambda url, i=None: small):
            self.assertFalse(s.fetch_places(dry=True)[1])   # a dry run doesn't count as confirmation
            self.assertFalse(s.fetch_places()[1])
            self.assertEqual(e.count, 40)
            self.assertTrue(s.fetch_places()[1])
            self.assertEqual(e.count, 5)

    def test_uses_stored_list_id(self):
        s = self.syncer(ListEntry(url="https://maps.app.goo.gl/x", id="LISTID", title="A"))
        with mock.patch.object(maps, "fetch_list", return_value=mlist("A", [place("1", "x", ["A"])])) as f:
            s.fetch_places()
        f.assert_called_with("https://maps.app.goo.gl/x", "LISTID")

    def test_removed_tags_kept_when_deletes_skipped(self):
        s = self.syncer(ListEntry(url="a", title="A", count=1), ListEntry(url="b", title="B", count=1))
        s.cfg.removed_tags = ["Old"]
        db = FakeDB([page("old", "Old row", "9", ["Old"])])

        def fetch(url, i=None):
            if url == "b":
                raise maps.MapsError("offline")
            return mlist("A", [place("1", "x", ["A"])])

        with mock.patch.object(maps, "fetch_list", fetch), mock.patch.object(sync, "NotionDB", lambda c, d: db):
            plan = s.run(dry=False)
        self.assertTrue(plan.trash_blocked)
        self.assertEqual(s.cfg.removed_tags, ["Old"])


class ConfigTest(unittest.TestCase):
    def tearDown(self):
        for f in (config.PATH, config.PATH.with_name("config.json.bad")):
            f.unlink(missing_ok=True)

    def test_sync_state_does_not_overwrite_settings(self):
        Config(database="db", lists=[ListEntry(url="a"), ListEntry(url="b")], removed_tags=["X"]).save()
        s = ListGuardTest.syncer(self, *Config.load().lists)
        s.cfg.lists[0].title, s.cfg.last_sync_ok = "A", 5.0
        # meanwhile the window changes the database, removes list b and removes another list
        config.edit(lambda c: (setattr(c, "database", "new"), c.lists.pop(), c.removed_tags.append("Y")))
        s._save_state(cleared={"X"})
        c = Config.load()
        self.assertEqual((c.database, [e.url for e in c.lists], c.lists[0].title), ("new", ["a"], "A"))
        self.assertEqual((c.last_sync_ok, c.removed_tags), (5.0, ["Y"]))

    def test_unreadable_config_is_kept_aside(self):
        config.PATH.write_text('{"database": "db", "lists": [')
        self.assertEqual(Config.load().database, "")
        self.assertTrue(config.PATH.with_name("config.json.bad").exists())
        config.PATH.write_text('{"database": "db", "future": 1, "lists": [{"url": "a", "new_field": 2}]}')
        self.assertEqual(Config.load().lists[0].url, "a")


class PinTest(unittest.TestCase):
    def test_dropped_pin_is_kept_and_keyed_by_coordinates(self):
        item = [None, [None, None, "", None, "", [None, None, 45.5430197, 10.2234334]], "45°32'34.9\"N 10°13'24.4\"E", ""]
        body = ")]}'\n" + __import__("json").dumps([[["L"], 4, None, None, "Visited", "", None, None, [item]]])
        with mock.patch.object(maps, "_get", return_value=("", body)):
            ml = maps.fetch_list("x", "LISTID")
        p = ml.places[0]
        self.assertTrue(p.is_pin)
        self.assertEqual(p.link, "https://www.google.com/maps?q=45.543020,10.223433")
        self.assertEqual(maps.key_from_link(p.link), p.cid)
        self.assertEqual(maps.key_from_link("https://www.google.com/maps?cid=12"), "12")
        self.assertEqual(maps.key_from_link("https://example.com"), "")

    def test_full_reply_counts_as_unreadable(self):
        item = [None, [None, None, "", None, "", [None, None, 1.0, 2.0], None, [0, 1]], "x", ""]
        body = __import__("json").dumps([[["L"], 4, None, None, "Big", "", None, None, [item] * maps.LIMIT]])
        with mock.patch.object(maps, "_get", return_value=("", body)), self.assertRaises(maps.MapsError):
            maps.fetch_list("x", "LISTID")


class CreateTest(unittest.TestCase):
    def test_lost_reply_does_not_duplicate(self):
        calls = []

        class C:
            def request(self, method, path, body=None, retry_unsafe=True):
                calls.append(path)
                if path == "/pages":
                    raise NotionAmbiguous("dropped")
                return {"results": [{"id": "made"}]}

        db = NotionDB(C(), DB)
        db.data_source_id = DS
        with mock.patch.object(time, "sleep"):
            got = db.create({"Name": {"title": []}, "Link": {"url": "https://www.google.com/maps?cid=1"}})
        self.assertEqual(got, {"id": "made"})
        self.assertEqual(calls, ["/pages", f"/data_sources/{DS}/query"])


class DetailsCacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = JsonCache(Path(self.tmp.name) / "p.json")
        patcher = mock.patch.object(place_details, "_cache", self.cache)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)
        place_details.take_stats()

    def test_miss_is_cached_for_a_week(self):
        with mock.patch.object(place_details, "_lookup", return_value=None) as lk:
            self.assertIsNone(place_details.fetch("30", Path("m")))
            self.assertIsNone(place_details.fetch("30", Path("m")))
        self.assertEqual(lk.call_count, 1)
        self.assertEqual(place_details.take_stats(), (0, 1))

    def test_old_details_refresh_and_survive_a_failed_refresh(self):
        d = place_details.Details("blurb", "Cafe", "1 Road")
        self.cache.set("30", {"v": place_details.CACHE_VERSION, "t": time.time() - 200 * 86400, **d.__dict__})
        with mock.patch.object(place_details, "_lookup", return_value=None) as lk:
            self.assertEqual(place_details.fetch("30", Path("m")), d)    # refresh failed: keep old details
            self.assertEqual(place_details.fetch("30", Path("m")), d)    # and don't retry straight away
        self.assertEqual(lk.call_count, 1)

    def test_fresh_details_are_not_refetched(self):
        d = place_details.Details("blurb", "Cafe", "1 Road")
        self.cache.set("30", {"v": place_details.CACHE_VERSION, **d.__dict__})   # pre-timestamp entry
        with mock.patch.object(place_details, "_lookup") as lk:
            self.assertEqual(place_details.fetch("30", Path("m")), d)
        lk.assert_not_called()


class ScheduleTest(unittest.TestCase):
    def test_due(self):
        now = 1_000_000.0
        cfg = Config(auto_interval="hourly", last_sync_ok=now - 3600 + 300)
        self.assertTrue(schedule.due(cfg, now))          # within the slack
        cfg.last_sync_ok = now - 600
        self.assertFalse(schedule.due(cfg, now))
        cfg.auto_interval = "off"
        self.assertFalse(schedule.due(cfg, now - 10 * 86400))

    def test_due_at_time_of_day(self):
        import datetime as dt
        ts = lambda *a: dt.datetime(2026, 11, *a).timestamp()       # noqa: E731  (Nov 23 2026 is a Monday)
        cfg = Config(auto_interval="daily", auto_time="09:30", last_sync_ok=ts(22, 10, 0))
        self.assertFalse(schedule.due(cfg, ts(23, 9, 0)))     # before today's time
        self.assertTrue(schedule.due(cfg, ts(23, 9, 31)))
        self.assertTrue(schedule.due(cfg, ts(23, 15, 0)))     # missed 9:30 (asleep), catch up later
        cfg.last_sync_ok = ts(23, 9, 25)                       # synced by hand just before
        self.assertFalse(schedule.due(cfg, ts(23, 9, 31)))
        cfg = Config(auto_interval="weekly", auto_time="08:00", auto_day=2, last_sync_ok=ts(18, 8, 1))
        self.assertFalse(schedule.due(cfg, ts(24, 23, 0)))    # Tuesday
        self.assertTrue(schedule.due(cfg, ts(25, 8, 1)))      # Wednesday 08:01
        self.assertEqual(schedule.describe(cfg), "Every Wed at 08:00")

    def supplies(self, **devs):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(root))
        for name, files in devs.items():
            (root / name).mkdir()
            for k, v in files.items():
                (root / name / k).write_text(v)
        return root

    def test_ac_power(self):
        bat = {"type": "Battery", "scope": "System"}
        self.assertFalse(schedule.on_ac_power(self.supplies(BAT0=bat, AC={"type": "Mains", "online": "0"})))
        self.assertTrue(schedule.on_ac_power(self.supplies(BAT0=bat, AC={"type": "Mains", "online": "1"})))
        self.assertTrue(schedule.on_ac_power(self.supplies(ucsi={"type": "USB", "online": "1"}, BAT1=bat)))
        # a desktop with only a wireless mouse battery counts as plugged in
        self.assertTrue(schedule.on_ac_power(self.supplies(mouse={"type": "Battery", "scope": "Device"})))

    def test_one_sync_at_a_time(self):
        import fcntl
        s = ListGuardTest.syncer(self, ListEntry(url="a", title="A"))
        with open(sync.CACHE_DIR / "sync.lock", "w") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(sync.SyncBusy):
                s.run(dry=True)


class HardeningTest(unittest.TestCase):
    def test_only_real_goo_gl_hosts_are_followed(self):
        with mock.patch.object(maps.urllib.request, "urlopen") as op:
            for bad in ("https://goo.gl.evil.example/x", "https://evilgoo.gl/x", "file://goo.gl/etc/passwd"):
                with self.assertRaises(maps.MapsError):
                    maps.resolve_list_id(bad)
            op.assert_not_called()

    def test_unit_paths_are_escaped(self):
        self.assertEqual(schedule._unit_path('/a%b"c\\d'), '/a%%b\\"c\\\\d')


if __name__ == "__main__":
    unittest.main()
