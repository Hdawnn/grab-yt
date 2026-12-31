#!/bin/sh
# Installe l'application pour l'utilisateur courant. Désinstallation : ./install.sh --uninstall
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
    echo "Application désinstallée."
    exit 0
fi

mkdir -p "$(dirname "$app")" "$(dirname "$entry")" "$(dirname "$icon")"
cp -r "$here/ytdownloader" "$app"
cp "$app/_internal/ytdownloader/assets/icon.png" "$icon"
cat > "$entry" <<EOF
[Desktop Entry]
Type=Application
Name=GRAB-ytb
Comment=Télécharger des vidéos et de la musique
Exec="$app/ytdownloader"
Icon=ytdownloader
Categories=AudioVideo;Network;
StartupWMClass=ytdownloader
EOF
echo "Installé. Lance « GRAB-ytb » depuis le menu des applications."
