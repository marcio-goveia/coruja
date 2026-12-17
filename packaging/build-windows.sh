#!/usr/bin/env bash
# Build the Windows release: an Inno Setup installer and a portable .zip.
# Runs on Windows in Git Bash (as on the GitHub runner), with uv and Inno Setup 6.
#
# ffmpeg.exe is cross-compiled on Linux (packaging/build-ffmpeg.sh windows); put it, with its
# COPYING.LGPLv2.1, in packaging/build/ffmpeg-windows/ (bin/ffmpeg.exe) before running this.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
BUILD="$HERE/build"
DIST="$ROOT/dist"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/src/tapo_c200/__init__.py")"
FFMPEG="$BUILD/ffmpeg-windows/bin/ffmpeg.exe"
BUNDLE="$BUILD/dist/tapo-c200"
ICON="$BUILD/tapo-c200.ico"

log() { printf '\n==> %s\n' "$*"; }
[ -f "$FFMPEG" ] || { echo "missing $FFMPEG (packaging/build-ffmpeg.sh windows, on Linux)" >&2; exit 1; }

log "PyInstaller bundle ($VERSION)"
cd "$ROOT"
uv sync --locked --quiet --group build
mkdir -p "$BUILD" "$DIST"
uv run --no-sync python "$HERE/make_icon.py" "$HERE/io.github.marcio_goveia.TapoC200.svg" "$ICON"
TAPO_FFMPEG_BINARY="$FFMPEG" TAPO_ICON="$ICON" uv run --no-sync pyinstaller --noconfirm --clean \
    --log-level WARN --distpath "$BUILD/dist" --workpath "$BUILD/pyinstaller" "$HERE/tapo-c200.spec"

log "Self-test of the bundle"
"$HERE/windows/self-test.sh" "$BUNDLE/tapo-c200.exe"

log "Portable .zip"
ZIP="$DIST/tapo-c200-$VERSION-windows-x64-portable.zip"
rm -f "$ZIP"
(cd "$BUILD/dist" && 7z a -tzip -mx=9 -bso0 -bsp0 "$ZIP" tapo-c200)
echo "$ZIP"

log "Installer"
ISCC="$(command -v iscc || command -v ISCC || true)"
[ -n "$ISCC" ] || ISCC="/c/Program Files (x86)/Inno Setup 6/ISCC.exe"
"$ISCC" //Q "//DAppVersion=$VERSION" "//DBundleDir=$(cygpath -w "$BUNDLE")" \
    "//DOutputDir=$(cygpath -w "$DIST")" "//DIconFile=$(cygpath -w "$ICON")" \
    "$(cygpath -w "$HERE/windows/tapo-c200.iss")"
SETUP="$DIST/tapo-c200-$VERSION-windows-x64-setup.exe"
echo "$SETUP"

log "Installer test: silent install, self-test, uninstall"
TARGET="$BUILD/installed"
rm -rf "$TARGET"
"$SETUP" //VERYSILENT //SUPPRESSMSGBOXES //NORESTART //CURRENTUSER "//DIR=$(cygpath -w "$TARGET")"
"$HERE/windows/self-test.sh" "$TARGET/tapo-c200.exe"
"$TARGET/unins000.exe" //VERYSILENT //SUPPRESSMSGBOXES //NORESTART
for _ in $(seq 60); do  # the uninstaller finishes in a child process
    [ -e "$TARGET/tapo-c200.exe" ] || exit 0
    sleep 1
done
echo "uninstall left the app behind" >&2
exit 1
