#!/usr/bin/env bash
# Remove a user installation made by install.sh (settings in ~/.config/tapo-c200 are kept).
set -euo pipefail
APP_ID="io.github.marcio_goveia.TapoC200"
PREFIX="${XDG_DATA_HOME:-$HOME/.local/share}"
rm -rf "$HOME/.local/opt/tapo-c200"
rm -f "$HOME/.local/bin/tapo-c200" "$PREFIX/applications/$APP_ID.desktop" \
      "$PREFIX/icons/hicolor/scalable/apps/$APP_ID.svg" "$PREFIX/metainfo/$APP_ID.metainfo.xml"
update-desktop-database "$PREFIX/applications" 2>/dev/null || true
echo "Tapo C200 removed. Settings are kept in ~/.config/tapo-c200."
