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
| Link | `https://www.google.com/maps?cid=…`, the place's stable link and the key the sync matches rows on |
| Tags | the names of the lists the place is in (e.g. "Want to go") |

## Run

```bash
python3 app.py
```

Needs `python3-pyside6` (already installed on Fedora 45 here). Nothing else is pip-installed. `./install.sh` adds a
launcher to the app menu, and `./install.sh --remove` takes it away again.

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

## How the sync behaves

- **Mirror.** New places are added, changed fields are updated, and a place removed from every synced list is moved
  to Notion's trash. Trash is the only delete Notion's API offers, and pages stay restorable there for 30 days.
- **Tags you add yourself are kept.** If a removed place still carries a tag that isn't a synced list's name, the
  row stays and only the list tags are dropped. Rows without a Google Maps link (ones you made by hand) are never
  touched.
- **No mass deletes by accident.** Nothing is trashed if any list failed to load or if the lists came back empty.
- **Columns.** Missing columns are added on the first sync. Existing columns are never renamed, retyped or removed.
  If one has the wrong type, the sync stops and says which one.
- **Access is limited to one database.** The integration can only see what you share with it, and the app also checks
  each page's parent before changing or trashing it. It refuses any page that isn't in the configured database.
- **Removing a list from the app** stops syncing it. Its rows are cleaned up on the next sync, like any removed place
  (as long as at least one list is still set up; otherwise there is nothing to sync).
- **Renamed lists:** the old tag is replaced with the new name on the next sync.

## Where things live

- Settings: `~/.config/maps-notion-backup/config.json` (mode 600)
- Notion secret: the desktop keyring (`secret-tool`, service `maps-notion-backup`); if no keyring is available,
  the config file
- Caches: `~/.cache/maps-notion-backup/` (`places.json` for place details, `geo.json` for addresses). Delete
  `places.json` to look every place up again.
- moli: `~/.local/share/maps-notion-backup/bin/moli/` (the app's **Install moli** button downloads the latest
  release there)

## Limits

- The list and place data come from Google Maps' web client, not a public API, so a change on Google's side can
  break them. If list reading breaks, nothing is deleted (see above). If place pages change, Description and Category
  stop updating, but the existing values stay.
- Place pages are read with Google's "reject all" cookie choice, so the consent wall doesn't block them in the EU.

## Development

```bash
python3 -m unittest discover tests                  # the mirror logic and the database guard, offline
python3 maps.py <list link>                         # print a list
python3 place_details.py <cid> …                    # Google's details for places
QT_QPA_PLATFORM=offscreen python3 app.py --screenshot /tmp/shot   # light and dark screenshots of each page
```

`qml/M3E/` is a vendored copy of the M3E module (see `qml/M3E/UPSTREAM`), and `fonts/` holds Google's Material
Icons Round (Apache 2.0), loaded by the app only, so no system font package is needed.
