#!/usr/bin/env bash
# Install Tapo C200 for the current user (no root needed).
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
APP_ID="io.github.marcio_goveia.TapoC200"
PREFIX="${XDG_DATA_HOME:-$HOME/.local/share}"
TARGET="$HOME/.local/opt/tapo-c200"

rm -rf "$TARGET" && mkdir -p "$(dirname "$TARGET")" "$HOME/.local/bin"
cp -a "$SRC/app" "$TARGET"
ln -sf "$TARGET/tapo-c200" "$HOME/.local/bin/tapo-c200"
install -Dm644 "$SRC/share/icons/hicolor/scalable/apps/$APP_ID.svg" "$PREFIX/icons/hicolor/scalable/apps/$APP_ID.svg"
install -Dm644 "$SRC/share/metainfo/$APP_ID.metainfo.xml" "$PREFIX/metainfo/$APP_ID.metainfo.xml"
mkdir -p "$PREFIX/applications"
sed "s|^Exec=.*|Exec=$TARGET/tapo-c200|" "$SRC/share/applications/$APP_ID.desktop" > "$PREFIX/applications/$APP_ID.desktop"
update-desktop-database "$PREFIX/applications" 2>/dev/null || true
gtk-update-icon-cache -q "$PREFIX/icons/hicolor" 2>/dev/null || true
echo "Installed to $TARGET. Open 'Tapo C200' from the applications menu or run: tapo-c200"
