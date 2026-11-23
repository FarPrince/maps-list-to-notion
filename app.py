#!/usr/bin/env python3
"""Maps → Notion backup: a Qt Quick (Material 3 Expressive) front end for sync.py."""
from __future__ import annotations

import sys
import threading
import traceback
from pathlib import Path

from PySide6.QtCore import Property, QFileSystemWatcher, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QFontDatabase, QGuiApplication, QIcon, QPalette
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow  # noqa: F401 — so root objects come back as QQuickWindow

import maps
import place_details
import schedule
import theme
import config
from config import Config, ListEntry
from notion import MANAGED, Client, NotionDB, NotionError, parse_database_id
from sync import Cancelled, MassMismatch, Syncer, tag_name

HERE = Path(__file__).resolve().parent
APP_ID = "io.github.farprince.MapsNotionBackup"


class Backend(QObject):
    changed = Signal()
    schemeChanged = Signal()
    logChanged = Signal()
    progressChanged = Signal()
    # emitted from worker threads; Qt queues them onto the GUI thread
    _log = Signal(str)
    _progress = Signal(str, float)
    _done = Signal(str, str)      # kind, message

    def __init__(self):
        super().__init__()
        self.cfg = Config.load()
        self._busy = ""
        self._status = ""
        self._progress_v = 0.0
        self._log_text = ""
        self._conn = ""
        self._conn_ok = False
        self._has_token = bool(self.cfg.get_token())
        self._cancel = threading.Event()
        self._mismatch = None        # a MassMismatch the user may confirm by syncing again
        self._log.connect(self._append)
        self._progress.connect(self._set_progress)
        self._done.connect(self._finish)
        # Follow the KDE accent color live: kdeglobals is rewritten (replaced) when it changes, so watch its folder.
        self._scheme = self._make_scheme()
        self._watch = QFileSystemWatcher([str(theme.KDEGLOBALS.parent)])
        if theme.KDEGLOBALS.exists():
            self._watch.addPath(str(theme.KDEGLOBALS))
        self._watch.directoryChanged.connect(self._refresh_scheme)
        self._watch.fileChanged.connect(self._refresh_scheme)
        # The automatic sync writes the config too: reload it when it changes on disk.
        self._cfg_watch = QFileSystemWatcher([str(config.PATH.parent)])
        self._cfg_watch.directoryChanged.connect(self._reload_config)
        self._cfg_mtime = self._config_mtime()
        self._sched = ""
        if self.cfg.auto_interval != "off":
            self._sched = schedule.install(self.cfg)     # rewrites the unit, in case the app folder moved

    @staticmethod
    def _config_mtime() -> float:
        try:
            return config.PATH.stat().st_mtime
        except OSError:
            return 0.0

    def _reload_config(self, *_):
        # A running sync keeps its own copy and saves only what it owns, so reloading meanwhile is safe.
        m = self._config_mtime()
        if m == self._cfg_mtime:
            return
        self._reload()

    def _reload(self):
        self.cfg = Config.load()
        self._cfg_mtime = self._config_mtime()
        self.changed.emit()

    def _edit(self, change):
        """Changes settings through a locked read-modify-write, so the automatic sync's saves aren't lost."""
        self.cfg = config.edit(change)
        self._cfg_mtime = self._config_mtime()
        self.changed.emit()

    def _make_scheme(self) -> str:
        pal = QGuiApplication.palette().color(QPalette.ColorRole.Accent)
        return theme.scheme_json((pal.red(), pal.green(), pal.blue()))

    def _refresh_scheme(self, *_):
        if theme.KDEGLOBALS.exists() and str(theme.KDEGLOBALS) not in self._watch.files():
            self._watch.addPath(str(theme.KDEGLOBALS))
        new = self._make_scheme()
        if new != self._scheme:
            self._scheme = new
            self.schemeChanged.emit()

    # --- properties ----------------------------------------------------------------------
    def _lists(self):
        return [{"url": e.url, "title": e.title or "Not read yet", "count": e.count,
                 "lastSynced": e.last_synced} for e in self.cfg.lists]

    lists = Property("QVariantList", _lists, notify=changed)
    database = Property(str, lambda s: s.cfg.database, notify=changed)
    hasToken = Property(bool, lambda s: s._has_token, notify=changed)
    fetchDetails = Property(bool, lambda s: s.cfg.fetch_details, notify=changed)
    moliInstalled = Property(bool, lambda s: place_details.find_moli() is not None, notify=changed)
    busy = Property(str, lambda s: s._busy, notify=changed)
    connection = Property(str, lambda s: s._conn, notify=changed)
    connectionOk = Property(bool, lambda s: s._conn_ok, notify=changed)
    status = Property(str, lambda s: s._status, notify=progressChanged)
    progress = Property(float, lambda s: s._progress_v, notify=progressChanged)
    log = Property(str, lambda s: s._log_text, notify=logChanged)
    scheme = Property(str, lambda s: s._scheme, notify=schemeChanged)
    autoInterval = Property(str, lambda s: s.cfg.auto_interval, notify=changed)
    autoAcOnly = Property(bool, lambda s: s.cfg.auto_ac_only, notify=changed)
    autoTime = Property(str, lambda s: "%02d:%02d" % schedule.at_time(s.cfg), notify=changed)
    autoDay = Property(str, lambda s: str(s.cfg.auto_day % 7), notify=changed)
    autoStatus = Property(str, lambda s: s._auto_status(), notify=changed)
    canSchedule = Property(bool, lambda s: schedule.available(), notify=changed)

    def _auto_status(self) -> str:
        if self._sched.startswith("⚠"):
            return self._sched
        if self.cfg.auto_interval == "off":
            return ""
        when = schedule.describe(self.cfg)
        last = self.cfg.last_auto_result
        last = ("Last automatic sync: " + last) if last else "No automatic sync has run yet."
        return f"{when}. {last}" if when else last

    # --- plumbing ------------------------------------------------------------------------
    @Slot(str)
    def _append(self, line):
        self._log_text = (self._log_text + line + "\n")[-60000:]
        self.logChanged.emit()

    @Slot(str, float)
    def _set_progress(self, msg, frac):
        self._status, self._progress_v = msg, frac
        self.progressChanged.emit()

    @Slot(str, str)
    def _finish(self, kind, msg):
        self._busy = ""
        if kind == "conn":
            self._conn_ok = not msg.startswith("⚠")
            self._conn = msg
        elif msg:
            self._set_progress(msg, 1 if kind == "ok" else 0)
        self._reload()          # pick up what the work saved

    def _run(self, name, fn):
        if self._busy:
            return
        self._busy = name
        self._cancel.clear()
        self.changed.emit()

        def work():
            try:
                fn()
            except MassMismatch as e:
                self._mismatch = e.signature
                self._log.emit(f"⚠ {e}")
                self._done.emit("err", f"⚠ {e}")
            except Cancelled:
                self._log.emit("Stopped.")
                self._done.emit("err", "Stopped")
            except (NotionError, maps.MapsError) as e:
                self._log.emit(f"⚠ {e}")
                self._done.emit("conn" if name == "test" else "err", f"⚠ {e}")
            except Exception as e:  # noqa: BLE001
                self._log.emit(f"⚠ {type(e).__name__}: {e}\n{traceback.format_exc()}")
                self._done.emit("conn" if name == "test" else "err", f"⚠ {e}")

        threading.Thread(target=work, daemon=True).start()

    # --- lists ---------------------------------------------------------------------------
    @Slot(str)
    def addList(self, url):
        url = url.strip()
        if not url or any(e.url == url for e in self.cfg.lists):
            return

        def fn():
            self._progress.emit("Reading the list…", -1)
            ml = maps.fetch_list(url)

            def add(c):
                if any(e.id == ml.id or e.url == url for e in c.lists):
                    raise maps.MapsError(f"“{ml.title}” is already in your lists")
                c.lists.append(ListEntry(url=url, id=ml.id, title=tag_name(ml.title), count=len(ml.places)))

            config.edit(add)
            self._log.emit(f"Added “{ml.title}” ({len(ml.places)} places)")
            self._done.emit("ok", f"Added “{ml.title}”")

        self._run("add", fn)

    @Slot(int)
    def removeList(self, i):
        if 0 <= i < len(self.cfg.lists) and not self._busy:
            url = self.cfg.lists[i].url

            def remove(c):
                for gone in [e for e in c.lists if e.url == url]:
                    c.lists.remove(gone)
                    # its rows are cleaned up on the next sync
                    c.removed_tags += [t for t in [gone.title, *gone.old_titles] if t and t not in c.removed_tags]

            self._edit(remove)

    # --- notion --------------------------------------------------------------------------
    @Slot(str, str)
    def saveNotion(self, token, database):
        database = database.strip()
        if database:
            try:
                parse_database_id(database)
            except NotionError as e:
                self._conn, self._conn_ok = f"⚠ {e}", False
                self.changed.emit()
                return
            self._edit(lambda c: setattr(c, "database", database))
        if token.strip():
            try:
                where = self.cfg.set_token(token)
            except RuntimeError as e:
                self._conn, self._conn_ok = f"⚠ {e}", False
                self.changed.emit()
                return
            self._has_token = True
            self._append(f"Token saved in the {where}")
            self._reload()
        self.testConnection()

    @Slot()
    def testConnection(self):
        def fn():
            token = self.cfg.get_token()
            if not token or not self.cfg.database:
                raise NotionError("Enter the integration token and the database link")
            db = NotionDB(Client(token), self.cfg.database)
            name = db.connect()
            props = db.schema()
            wrong = [f"{n} ({props[n]['type']})" for n, t in MANAGED.items() if n in props and props[n]["type"] != t]
            missing = [n for n in MANAGED if n not in props]
            msg = f"Connected to “{name}”."
            if wrong:
                msg = f"⚠ Connected to “{name}”, but these columns have the wrong type: {', '.join(wrong)}"
            elif missing:
                msg += f" The first sync adds: {', '.join(missing)}."
            else:
                msg += " All columns are set up."
            self._done.emit("conn", msg)

        self._run("test", fn)

    # --- details -------------------------------------------------------------------------
    # --- automatic sync ------------------------------------------------------------------
    @Slot(str)
    def setAutoInterval(self, interval):
        self._reschedule("auto_interval", interval if interval in schedule.INTERVALS else "off")

    @Slot(str)
    def setAutoTime(self, hhmm):
        self._reschedule("auto_time", "%02d:%02d" % schedule.at_time(Config(auto_time=hhmm)))

    @Slot(str)
    def setAutoDay(self, day):
        self._reschedule("auto_day", int(day) % 7 if day.isdigit() else 0)

    def _reschedule(self, key, value):
        self._edit(lambda c: setattr(c, key, value))
        self._sched = schedule.install(self.cfg)
        self.changed.emit()

    @Slot(bool)
    def setAutoAcOnly(self, on):
        self._edit(lambda c: setattr(c, "auto_ac_only", on))

    @Slot(bool)
    def setFetchDetails(self, on):
        self._edit(lambda c: setattr(c, "fetch_details", on))

    @Slot()
    def installMoli(self):
        def fn():
            place_details.install_moli(lambda m: (self._log.emit(m), self._progress.emit(m, -1)))
            self._done.emit("ok", "moli installed")

        self._run("moli", fn)

    # --- sync ----------------------------------------------------------------------------
    def _sync(self, dry):
        def fn():
            allow, self._mismatch = (self._mismatch if not dry else None), None
            s = Syncer(self.cfg, self._log.emit, self._progress.emit, self._cancel, allow_mismatch=allow)
            plan = s.run(dry)
            self._done.emit("ok", ("Dry run: " if dry else "Synced: ") + plan.summary())

        self._run("dry" if dry else "sync", fn)

    @Slot()
    def dryRun(self):
        self._sync(True)

    @Slot()
    def sync(self):
        self._sync(False)

    @Slot()
    def cancel(self):
        self._cancel.set()


def main():
    if "--auto" in sys.argv:                # run by the systemd timer, no window
        sys.exit(schedule.run_auto())
    shot = None
    if "--screenshot" in sys.argv:          # off-screen check: --screenshot /path/prefix
        shot = sys.argv[sys.argv.index("--screenshot") + 1]
    QGuiApplication.setApplicationName("Maps to Notion")
    QGuiApplication.setDesktopFileName(APP_ID)
    app = QGuiApplication(sys.argv)
    icon = QIcon()
    for png in (HERE / "icons").glob("*.png"):
        icon.addFile(str(png))
    app.setWindowIcon(icon)
    QFontDatabase.addApplicationFont(str(HERE / "fonts/MaterialIconsRound-Regular.otf"))
    backend = Backend()
    engine = QQmlApplicationEngine()
    engine.addImportPath(str(HERE / "qml"))
    engine.setInitialProperties({"backend": backend})
    engine.load(QUrl.fromLocalFile(str(HERE / "qml/Main.qml")))
    if not engine.rootObjects():
        sys.exit(1)
    if shot:
        win = engine.rootObjects()[0]
        pages = ["lists", "notion", "sync"]
        state = {"i": 0}

        def step():
            if state["i"] < len(pages):
                page = state["i"]
                win.setProperty("page", pages[page])
                QTimer.singleShot(900, lambda: grab(f"{shot}-{pages[page]}.png"))
            else:
                app.quit()

        def grab(path):
            win.grabWindow().save(path)
            print("saved", path)
            state["i"] += 1
            step()

        QTimer.singleShot(500, step)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
