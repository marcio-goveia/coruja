#!/usr/bin/env bash
# Install Coruja for the current user (no root needed).
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
APP_ID="io.github.marcio_goveia.Coruja"
PREFIX="${XDG_DATA_HOME:-$HOME/.local/share}"
TARGET="$HOME/.local/opt/coruja"

# A user installation of the app's earlier name (Tapo C200 1.x)
if [ -d "$HOME/.local/opt/tapo-c200" ]; then
    rm -rf "$HOME/.local/opt/tapo-c200" "$HOME/.local/bin/tapo-c200" \
        "$PREFIX/applications/io.github.marcio_goveia.TapoC200.desktop" \
        "$PREFIX/icons/hicolor/scalable/apps/io.github.marcio_goveia.TapoC200.svg" \
        "$PREFIX/metainfo/io.github.marcio_goveia.TapoC200.metainfo.xml"
fi
rm -rf "$TARGET" && mkdir -p "$(dirname "$TARGET")" "$HOME/.local/bin"
cp -a "$SRC/app" "$TARGET"
ln -sf "$TARGET/coruja" "$HOME/.local/bin/coruja"
install -Dm644 "$SRC/share/icons/hicolor/scalable/apps/$APP_ID.svg" "$PREFIX/icons/hicolor/scalable/apps/$APP_ID.svg"
install -Dm644 "$SRC/share/metainfo/$APP_ID.metainfo.xml" "$PREFIX/metainfo/$APP_ID.metainfo.xml"
mkdir -p "$PREFIX/applications"
sed "s|^Exec=.*|Exec=$TARGET/coruja|" "$SRC/share/applications/$APP_ID.desktop" > "$PREFIX/applications/$APP_ID.desktop"
update-desktop-database "$PREFIX/applications" 2>/dev/null || true
gtk-update-icon-cache -q "$PREFIX/icons/hicolor" 2>/dev/null || true
echo "Installed to $TARGET. Open 'Coruja' from the applications menu or run: coruja"
