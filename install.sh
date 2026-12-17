#!/usr/bin/env bash
# Add a menu entry that runs this source checkout (for development; releases ship packages).
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
APP_ID="io.github.marcio_goveia.TapoC200"
chmod +x "$DIR/run.sh"
mkdir -p ~/.local/share/applications
rm -f ~/.local/share/applications/tapo-c200.desktop  # name used by older versions
sed -e "s|^Exec=.*|Exec=$DIR/run.sh|" -e "s|^Icon=.*|Icon=$DIR/src/tapo_c200/data/icon.svg|" \
    "$DIR/packaging/$APP_ID.desktop" > ~/.local/share/applications/$APP_ID.desktop
update-desktop-database ~/.local/share/applications 2>/dev/null || true
echo "Menu entry installed: look for 'Tapo C200' in the applications menu."
