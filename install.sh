#!/usr/bin/env bash
# Add a menu entry that runs this source checkout (for development; releases ship packages).
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
APP_ID="io.github.marcio_goveia.Coruja"
chmod +x "$DIR/run.sh"
mkdir -p ~/.local/share/applications
# Entries of the app's earlier names
rm -f ~/.local/share/applications/tapo-c200.desktop ~/.local/share/applications/io.github.marcio_goveia.TapoC200.desktop
sed -e "s|^Exec=.*|Exec=$DIR/run.sh|" -e "s|^Icon=.*|Icon=$DIR/src/coruja/data/icon.svg|" \
    "$DIR/packaging/$APP_ID.desktop" > ~/.local/share/applications/$APP_ID.desktop
update-desktop-database ~/.local/share/applications 2>/dev/null || true
echo "Menu entry installed: look for 'Coruja' in the applications menu."
