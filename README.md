<h1 align="center">Maps to Notion</h1>

<p align="center">
  <b>Back up your Google Maps saved lists into a Notion database.</b><br>
  A Qt Quick app in Material 3 Expressive style, written in Python with PySide6.
</p>

<p align="center">
  <img src="docs/images/lists.png" width="49%" alt="The Lists page with two synced Google Maps lists">
  <img src="docs/images/sync.png" width="49%" alt="The Sync page with Dry run, Sync now and automatic sync options">
</p>

*Screenshots use made-up lists.*

## Features

- **One row per place**, with name, your note, Google's summary and category, address, a stable Maps link and the lists it belongs to.
- **A real mirror.** New places are added, changed fields are updated, and places removed from every list go to Notion's trash (restorable for 30 days).
- **Safe by default.** Mass deletes are guarded, the app only ever touches the one database you connect, and rows you made by hand are left alone.
- **Dry run** shows what would change before you sync.
- **Automatic sync** hourly, daily or weekly through a systemd user timer.
- Follows your KDE accent color. The window is always dark.

## Install

On Fedora, download the RPM from the [latest release](https://github.com/FarPrince/maps-list-to-notion/releases/latest):

```bash
sudo dnf install ./maps-notion-backup-*.noarch.rpm
```

It adds *Maps to Notion* to the app menu and a `maps-notion-backup` command.

To run from a checkout, use `python3 app.py` (needs `python3-pyside6`, nothing is pip-installed). `./install.sh` adds a launcher for the checkout to the app menu, and `./install.sh --remove` takes it away.

## Set up

1. **Lists.** Paste each list's share link (Google Maps: Saved, the list, Share). The list must be viewable by anyone with the link.
2. **Notion.**
   1. Create an *internal* integration at <https://www.notion.so/profile/integrations> with read, update and insert content capabilities. Copy its secret.
   2. Create an empty database. In its ⋯ menu choose **Connections** and add the integration. Don't share any other page with it.
   3. In the app, paste the secret and the database link, then press **Save and test**.
3. **Sync.** Press **Dry run** to see what would change, then **Sync now**.
4. **Automatic sync (optional).** On the Sync page pick Hourly, Daily or Weekly, plus the time and weekday where they apply.

<p align="center">
  <img src="docs/images/notion.png" width="70%" alt="The Notion page with setup steps, secret and database link fields">
</p>

## What ends up in Notion

| Column | From |
|---|---|
| *title column* (e.g. Name) | the place's name |
| Note | the note you wrote on the place in the list |
| Description | Google's own summary of the place (read from its page with [moli](https://github.com/lexmount/moli)) |
| Category | Google's category, e.g. "Italian restaurant" |
| Address | the list's address; if it has none, the place page's; failing that, OpenStreetMap (Nominatim) |
| Link | `https://www.google.com/maps?cid=…`, the place's stable link and the key the sync matches rows on. Dropped pins (a spot with no Google place) get `https://www.google.com/maps?q=<lat>,<lng>`, their coordinates as the name, and an address from OpenStreetMap |
| Tags | the names of the lists the place is in (e.g. "Want to go") |

## How the sync behaves

- **Mirror.** Places removed from every synced list are moved to Notion's trash, the only delete the API offers.
- **Your own tags are kept.** If a removed place still carries a tag that isn't a synced list's name, the row stays and only the list tags are dropped. Rows without a Google Maps link are never touched.
- **No accidental mass deletes.** Nothing is trashed if any list failed to load or came back empty. If a list shrinks to less than half its size, deletions wait until a second sync sees the same count. If most rows stop matching while the lists are still full, the sync changes nothing and says so; press **Sync now** again to confirm. A list reply that hits the 5000-place limit counts as unreadable.
- **One bad row doesn't stop the rest.** A write Notion rejects is logged and retried next sync; the sync stops after 10 failures.
- **Columns.** Missing columns are added on the first sync. Existing ones are never renamed, retyped or removed. A column with the wrong type stops the sync and says which one.
- **One database only.** The integration only sees what you share with it, and the app also checks each page's parent before changing or trashing it.

<details>
<summary><b>More behavior: speed, locks, renamed lists, schedule details</b></summary>

- **Removing a list** stops syncing it. Its rows are cleaned up on the next sync, as long as at least one list is still set up.
- **Renamed lists:** the old tag is replaced with the new name on the next sync.
- **Speed.** A sync with nothing to change takes a couple of seconds. Writes go out three at a time, at Notion's limit of about 3 requests a second (roughly 2–3 minutes per 400 new rows). Google details are looked up once per place and cached.
- **One sync at a time.** The window and the automatic sync share a lock. Settings are saved with a locked read-and-merge, so a running sync never overwrites a setting you changed. An unreadable settings file is moved to `config.json.bad` rather than overwritten.
- **Automatic sync timing.** A systemd user timer (`maps-notion-backup.timer`) fires at the scheduled time and every hour. It syncs when the scheduled time has passed since the last good sync, the computer is online and, with **Only when plugged in**, on AC power. A missed run happens within the hour after the computer is back. A manual sync up to 10 minutes before the scheduled time counts for it. A failure shows one desktop notification when it starts. Logs: `journalctl --user -u maps-notion-backup`.

</details>

## Where things live

- Settings: `~/.config/maps-notion-backup/config.json` (mode 600)
- Notion secret: the desktop keyring (`secret-tool`, service `maps-notion-backup`). Without a keyring, the config file.
- Caches: `~/.cache/maps-notion-backup/` (`places.json` for place details, `geo.json` for addresses). Details are looked up again after 90–120 days; places Google shows no details for are retried weekly. Delete `places.json` to look every place up again.
- moli: `~/.local/share/maps-notion-backup/bin/moli/`. The app's **Install moli** button downloads a fixed release there and checks its SHA-256 (`MOLI_VERSION` in `place_details.py` sets which).

## Limits

- List and place data come from Google Maps' web client, not a public API, so a change on Google's side can break them. If list reading breaks, nothing is deleted. If place pages change, Description and Category stop updating but keep their values, and the log warns when most lookups come back empty.
- Place pages are read with Google's "reject all" cookie choice, so the consent wall doesn't block them in the EU.

## Development

```bash
python3 -m unittest discover tests                  # the mirror logic and the database guard, offline
python3 maps.py <list link>                         # print a list
python3 place_details.py <cid> …                    # Google's details for places
QT_QPA_PLATFORM=offscreen python3 app.py --screenshot /tmp/shot   # screenshots of each page
```

`./packaging/build-rpm.sh <version>` builds the RPM from the committed tree into `dist/`.

`icons/` holds the app icon as PNGs from 16 to 512 px (drawn by `icons/make_icon.py`). `qml/M3E/` is a vendored copy of the M3E module from [material-3-expressive-qt](https://github.com/FarPrince/material-3-expressive-qt) (see `qml/M3E/UPSTREAM`), and `fonts/` holds Google's Material Icons Round (Apache 2.0).

## License

GPL-3.0-or-later. See [LICENSE](LICENSE). The bundled Material Icons Round font is Apache 2.0.
