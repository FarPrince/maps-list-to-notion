#!/bin/sh
# Adds (or with --remove, removes) an app-menu launcher for Maps to Notion.
set -e
DIR=$(cd "$(dirname "$0")" && pwd)
DEST="${XDG_DATA_HOME:-$HOME/.local/share}/applications/io.github.farprince.MapsNotionBackup.desktop"
if [ "$1" = "--remove" ]; then rm -f "$DEST"; echo "Removed $DEST"; exit 0; fi
mkdir -p "$(dirname "$DEST")"
cat > "$DEST" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Maps to Notion
Comment=Back up Google Maps lists to a Notion database
Exec=python3 "$DIR/app.py"
Icon=map
Terminal=false
Categories=Utility;
StartupWMClass=io.github.farprince.MapsNotionBackup
DESKTOP
update-desktop-database "$(dirname "$DEST")" 2>/dev/null || true
echo "Installed $DEST"
