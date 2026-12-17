#!/usr/bin/env bash
# Remove a user installation made by install.sh (settings in ~/.config/coruja are kept).
set -euo pipefail
APP_ID="io.github.marcio_goveia.Coruja"
PREFIX="${XDG_DATA_HOME:-$HOME/.local/share}"
rm -rf "$HOME/.local/opt/coruja"
rm -f "$HOME/.local/bin/coruja" "$PREFIX/applications/$APP_ID.desktop" \
      "$PREFIX/icons/hicolor/scalable/apps/$APP_ID.svg" "$PREFIX/metainfo/$APP_ID.metainfo.xml"
update-desktop-database "$PREFIX/applications" 2>/dev/null || true
echo "Coruja removed. Settings are kept in ~/.config/coruja."
