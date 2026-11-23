# Maps to Notion

Backs up Google Maps saved lists into a Notion database. A Qt Quick app in the Material 3 Expressive style
([material-3-expressive-qt](https://github.com/FarPrince/material-3-expressive-qt)), written in Python with PySide6.

Each place becomes one row:

| Column | From |
|---|---|
| *title column* (e.g. Name) | the place's name |
| Note | the note you wrote on the place in the list |
| Description | Google's own summary of the place (read from its page with [moli](https://github.com/lexmount/moli)) |
| Category | Google's category, e.g. "Italian restaurant" |
| Address | the list's address; if it has none, the place page's; failing that, OpenStreetMap (Nominatim) |
| Link | `https://www.google.com/maps?cid=…`, the place's stable link and the key the sync matches rows on. Dropped pins (a spot with no Google place) get `https://www.google.com/maps?q=<lat>,<lng>`, their coordinates as the name, and an address from OpenStreetMap |
| Tags | the names of the lists the place is in (e.g. "Want to go") |

## Install

On Fedora, install the RPM from the [latest release](https://github.com/FarPrince/maps-list-to-notion/releases/latest):

```bash
sudo dnf install ./maps-notion-backup-*.noarch.rpm
```

It adds *Maps to Notion* to the app menu and a `maps-notion-backup` command.

To run from a checkout instead: `python3 app.py`. That needs `python3-pyside6`; nothing is pip-installed.
`./install.sh` adds a launcher for the checkout to the app menu, and `./install.sh --remove` takes it away again.

## Setup

1. **Lists:** paste each list's share link (in Google Maps: Saved → the list → Share). The list must be viewable by
   anyone with the link.
2. **Notion:**
   1. Create an *internal* integration at <https://www.notion.so/profile/integrations> with the capabilities
      read, update and insert content. Copy its secret.
   2. Create an empty database. In its ⋯ menu choose **Connections** and add the integration. Don't share any other
      page with it.
   3. In the app, paste the secret and the database link and press **Save and test**.
3. **Sync:** press **Dry run** to see what would change, then **Sync now**.
4. **Automatic sync (optional):** on the Sync page pick Hourly, Daily or Weekly, and for Daily and Weekly the time
   (and the weekday). A systemd user timer (`maps-notion-backup.timer`) fires at that time and every hour, and
   syncs when the scheduled time has passed since the last good sync, the computer is online and, with **Only when
   plugged in**, on AC power. A run missed because the computer was off, asleep or on battery happens within the
   hour after it's back. A sync you started by hand up to 10 minutes before the scheduled time counts for it. A
   failure, including a list that can't be read, shows one desktop notification when it starts (not every hour).
   Logs:
   `journalctl --user -u maps-notion-backup`.

The window is always dark and takes its colors from the KDE accent color, following it when it changes.

## How the sync behaves

- **Mirror.** New places are added, changed fields are updated, and a place removed from every synced list is moved
  to Notion's trash. Trash is the only delete Notion's API offers, and pages stay restorable there for 30 days.
- **Tags you add yourself are kept.** If a removed place still carries a tag that isn't a synced list's name, the
  row stays and only the list tags are dropped. Rows without a Google Maps link (ones you made by hand) are never
  touched.
- **No mass deletes by accident.** Nothing is trashed if any list failed to load or came back empty. If a list
  suddenly shrinks to less than half its size, deletions wait until a second sync sees the same count. If most rows
  stop matching any place while the lists are still full (what a change in how Google identifies places would
  look like), the sync changes nothing and says so; pressing **Sync now** again confirms it. A list reply that
  hits the app's 5000-place limit counts as unreadable.
- **One bad row doesn't stop the rest.** A write Notion rejects is logged and retried on the next sync; the sync
  stops only after 10 failures.
- **Columns.** Missing columns are added on the first sync. Existing columns are never renamed, retyped or removed.
  If one has the wrong type, the sync stops and says which one.
- **Access is limited to one database.** The integration can only see what you share with it, and the app also checks
  each page's parent before changing or trashing it. It refuses any page that isn't in the configured database.
- **Removing a list from the app** stops syncing it. Its rows are cleaned up on the next sync, like any removed place
  (as long as at least one list is still set up; otherwise there is nothing to sync).
- **Renamed lists:** the old tag is replaced with the new name on the next sync.
- **Speed.** A sync with nothing to change takes a couple of seconds. Writes go out three at a time, at Notion's
  limit of about 3 requests a second (roughly 2–3 minutes per 400 new rows). Google details are looked up once per
  place and cached, so only new places slow a sync down.
- **One sync at a time.** The window and the automatic sync share a lock, so they never write at the same time.
  Settings are saved with a locked read-and-merge, so a sync never overwrites a setting you changed while it ran.
  If the settings file can't be read, it's moved to `config.json.bad` rather than overwritten.

## Where things live

- Settings: `~/.config/maps-notion-backup/config.json` (mode 600)
- Notion secret: the desktop keyring (`secret-tool`, service `maps-notion-backup`); if no keyring is available,
  the config file
- Caches: `~/.cache/maps-notion-backup/` (`places.json` for place details, `geo.json` for addresses). Place
  details are looked up again after 90–120 days, and places Google shows no details for are retried weekly. Delete
  `places.json` to look every place up again now.
- moli: `~/.local/share/maps-notion-backup/bin/moli/` (the app's **Install moli** button downloads a fixed
  release there and checks its SHA-256; `MOLI_VERSION` in `place_details.py` sets which)

## Limits

- The list and place data come from Google Maps' web client, not a public API, so a change on Google's side can
  break them. If list reading breaks, nothing is deleted (see above). If place pages change, Description and Category
  stop updating, but the existing values stay, and the sync log warns when most lookups come back empty.
- Place pages are read with Google's "reject all" cookie choice, so the consent wall doesn't block them in the EU.

## Development

```bash
python3 -m unittest discover tests                  # the mirror logic and the database guard, offline
python3 maps.py <list link>                         # print a list
python3 place_details.py <cid> …                    # Google's details for places
QT_QPA_PLATFORM=offscreen python3 app.py --screenshot /tmp/shot   # screenshots of each page
```

`./packaging/build-rpm.sh <version>` builds the RPM from the committed tree into `dist/`.

`icons/` holds the app icon as PNGs from 16 to 512 px (drawn by `icons/make_icon.py`, installed into the icon theme by `./install.sh`). `qml/M3E/` is a vendored copy of the M3E module (see `qml/M3E/UPSTREAM`), and `fonts/` holds Google's Material
Icons Round (Apache 2.0), loaded by the app only, so no system font package is needed.
