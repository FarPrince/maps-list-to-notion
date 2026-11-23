#!/bin/sh
# Adds (or with --remove, removes) an app-menu launcher for Maps to Notion.
set -e
DIR=$(cd "$(dirname "$0")" && pwd)
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
ID=io.github.farprince.MapsNotionBackup
DEST="$DATA/applications/$ID.desktop"
SIZES="16 22 24 32 48 64 128 256 512"
rm -f "$DATA/icons/hicolor/scalable/apps/$ID.svg"     # an earlier version's icon
if [ "$1" = "--remove" ]; then
    rm -f "$DEST"
    for n in $SIZES; do rm -f "$DATA/icons/hicolor/${n}x${n}/apps/$ID.png"; done
    echo "Removed $DEST"; exit 0
fi
mkdir -p "$(dirname "$DEST")"
for n in $SIZES; do
    mkdir -p "$DATA/icons/hicolor/${n}x${n}/apps"
    cp "$DIR/icons/$n.png" "$DATA/icons/hicolor/${n}x${n}/apps/$ID.png"
done
cat > "$DEST" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Maps to Notion
Comment=Back up Google Maps lists to a Notion database
Exec=python3 "$DIR/app.py"
Icon=$ID
Terminal=false
Categories=Utility;
StartupWMClass=io.github.farprince.MapsNotionBackup
DESKTOP
update-desktop-database "$(dirname "$DEST")" 2>/dev/null || true
touch "$DATA/icons/hicolor" 2>/dev/null || true
echo "Installed $DEST"
