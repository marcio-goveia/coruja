#!/usr/bin/env bash
# Cria o atalho no menu de aplicativos (Zorin/GNOME)
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
chmod +x "$DIR/run.sh"
mkdir -p ~/.local/share/applications
cat > ~/.local/share/applications/tapo-c200.desktop <<DESK
[Desktop Entry]
Type=Application
Name=Tapo C200
Comment=Monitorar e controlar a câmera Tapo C200
Exec=$DIR/run.sh
Icon=$DIR/tapo_c200/icon.svg
Terminal=false
Categories=AudioVideo;Video;Security;
StartupWMClass=tapo-c200
DESK
update-desktop-database ~/.local/share/applications 2>/dev/null || true
echo "Atalho instalado: procure por 'Tapo C200' no menu."
