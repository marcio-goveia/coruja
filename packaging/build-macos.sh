#!/usr/bin/env bash
# Build the macOS release for this Mac's architecture (arm64 or x86_64): an app bundle
# (PyInstaller) with a minimal ffmpeg, in a .dmg. The app is ad-hoc signed, not notarized.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
BUILD="$HERE/build"
DIST="$ROOT/dist"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/src/tapo_c200/__init__.py")"
ARCH="$(uname -m)"
FFMPEG="$BUILD/ffmpeg-macos-$ARCH/bin/ffmpeg"
APP="$BUILD/dist/Tapo C200.app"
ICON="$BUILD/tapo-c200.icns"
DMG="$DIST/tapo-c200-$VERSION-macos-$ARCH.dmg"

log() { printf '\n==> %s\n' "$*"; }

self_test() {  # self_test <app bundle>
    local report
    report="$(mktemp -d)/self-test.txt"
    "$1/Contents/MacOS/tapo-c200" --self-test "$report" >/dev/null 2>&1 || true
    cat "$report"
    grep -q "SELF-TEST PASSED" "$report"
}

[ -x "$FFMPEG" ] || "$HERE/build-ffmpeg.sh" macos

log "PyInstaller app bundle ($VERSION, $ARCH)"
cd "$ROOT"
uv sync --locked --quiet --group build
mkdir -p "$BUILD" "$DIST"
uv run --no-sync python "$HERE/make_icon.py" "$HERE/io.github.marcio_goveia.TapoC200.svg" "$ICON"
TAPO_FFMPEG_BINARY="$FFMPEG" TAPO_ICON="$ICON" uv run --no-sync pyinstaller --noconfirm --clean \
    --log-level WARN --distpath "$BUILD/dist" --workpath "$BUILD/pyinstaller" "$HERE/tapo-c200.spec"
# One consistent ad-hoc signature for the whole bundle (Apple Silicon refuses unsigned code).
codesign --force --deep --sign - "$APP"
codesign --verify --deep --strict "$APP"
/usr/libexec/PlistBuddy -c "Print :NSLocalNetworkUsageDescription" "$APP/Contents/Info.plist"

log "Self-test of the app"
self_test "$APP"

log "Disk image"
stage="$BUILD/dmg"
rm -rf "$stage" && mkdir -p "$stage"
cp -R "$APP" "$stage/"
ln -s /Applications "$stage/Applications"
rm -f "$DMG"
hdiutil create -quiet -volname "Tapo C200 $VERSION" -srcfolder "$stage" -fs HFS+ -format UDZO -ov "$DMG"
echo "$DMG"

log "Disk image test"
mount="$(mktemp -d)"
hdiutil attach -quiet -nobrowse -readonly -mountpoint "$mount" "$DMG"
trap 'hdiutil detach -quiet "$mount" || true' EXIT
self_test "$mount/Tapo C200.app"
