#!/bin/sh
# Installs the app for the current user. To uninstall: ./install.sh --uninstall
set -eu

here=$(cd "$(dirname "$0")" && pwd)
data="${XDG_DATA_HOME:-$HOME/.local/share}"
app="$HOME/.local/opt/ytdownloader"
entry="$data/applications/ytdownloader.desktop"
icon="$data/icons/hicolor/256x256/apps/ytdownloader.png"

rm -rf "$app"
if [ "${1:-}" = "--uninstall" ]; then
    rm -f "$entry" "$icon"
    rm -rf "$data/ytdownloader/tools"
    echo "App uninstalled."
    exit 0
fi

mkdir -p "$(dirname "$app")" "$(dirname "$entry")" "$(dirname "$icon")"
cp -r "$here/ytdownloader" "$app"
cp "$app/_internal/ytdownloader/assets/icon.png" "$icon"
cat > "$entry" <<EOF
[Desktop Entry]
Type=Application
Name=GRAB-ytb
Comment=Download videos and music
Exec="$app/ytdownloader"
Icon=ytdownloader
Categories=AudioVideo;Network;
StartupWMClass=ytdownloader
EOF
echo "Installed. Start GRAB-ytb from the applications menu."
