#!/usr/bin/env bash
# Build release packages: AppImage, .deb, Flatpak bundle and portable .tar.gz.
#
#   packaging/build.sh [all|bundle|appimage|deb|flatpak|tar]...
#
# Every format ships the same self-contained bundle (PyInstaller) plus a minimal
# LGPL ffmpeg (packaging/build-ffmpeg.sh). Output goes to dist/.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
BUILD="$HERE/build"
DIST="$ROOT/dist"

APP_ID="io.github.marcio_goveia.TapoC200"
NAME="tapo-c200"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/src/tapo_c200/__init__.py")"
ARCH="x86_64"
BUNDLE="$BUILD/dist/$NAME"
FFMPEG="$BUILD/ffmpeg/bin/ffmpeg"
FLATPAK_RUNTIME_VERSION="26.08"

log() { printf '\n==> %s\n' "$*"; }

# ---------------------------------------------------------------- bundle
build_bundle() {
    [ -x "$FFMPEG" ] || "$HERE/build-ffmpeg.sh"
    log "PyInstaller bundle ($VERSION)"
    (cd "$ROOT" && uv sync --quiet --group build)
    "$ROOT/.venv/bin/pyinstaller" --noconfirm --clean --log-level ERROR \
        --distpath "$BUILD/dist" --workpath "$BUILD/pyinstaller" "$HERE/tapo-c200.spec"

    mkdir -p "$BUNDLE/bin" "$BUNDLE/licenses"
    install -m 755 "$FFMPEG" "$BUNDLE/bin/ffmpeg"
    cp "$ROOT/LICENSE" "$BUNDLE/licenses/LICENSE"
    cp "$BUILD/ffmpeg/COPYING.LGPLv2.1" "$BUNDLE/licenses/ffmpeg-COPYING.LGPLv2.1"
    cp "$HERE/THIRD-PARTY.md" "$BUNDLE/licenses/THIRD-PARTY.md"
    fix_permissions "$BUNDLE"
    check_bundle_libraries

    log "Self-test"
    (cd "$BUNDLE" && env -i HOME="$HOME" PATH=/usr/bin:/bin LANG=C.UTF-8 ./tapo-c200 --self-test 2>&1 \
        | grep -v XNNPACK)
}

# Libraries the bundle may take from the user's system: glibc and what every Linux desktop
# has (the .deb declares them in deb/control). Anything else must be inside the bundle.
SYSTEM_LIBRARIES_RE='^(ld-linux-x86-64|libc|libm|libdl|libpthread|librt|libresolv|libutil|libstdc\+\+|libgcc_s|libglib-2\.0|libgio-2\.0|libgobject-2\.0|libgthread-2\.0|libgmodule-2\.0|libdbus-1|libfontconfig|libfreetype|libexpat|libX11|libX11-xcb|libxcb|libwayland-(client|cursor|egl)|libEGL|libGL|libgbm|libdrm|libpulse|libz|libzstd|liblzma|libbz2|libbrotli(common|dec)|libreadline)\.so'

check_bundle_libraries() {
    log "Checking that the bundle is complete"
    local needed have missing
    needed="$(find "$BUNDLE" -type f \( -name '*.so*' -o -perm -u+x \) -exec objdump -p {} + 2>/dev/null \
        | awk '/NEEDED/ {print $2}' | sort -u)"
    have="$(find "$BUNDLE" -name '*.so*' -printf '%f\n' | sort -u)"
    missing="$(comm -23 <(echo "$needed") <(echo "$have") | grep -Ev "$SYSTEM_LIBRARIES_RE" || true)"
    if [ -n "$missing" ]; then
        echo "Libraries neither bundled nor provided by every system (install them on the build machine):" >&2
        echo "$missing" >&2
        exit 1
    fi
}

# Packages must not depend on the builder's umask: 755 for dirs/executables, 644 for the rest.
fix_permissions() { chmod -R u+rwX,go+rX,go-w "$@"; }

need_bundle() { [ -x "$BUNDLE/tapo-c200" ] && [ -x "$BUNDLE/bin/ffmpeg" ] || build_bundle; }

install_desktop_files() {  # install_desktop_files <prefix>/share
    local share="$1"
    install -Dm644 "$HERE/$APP_ID.desktop" "$share/applications/$APP_ID.desktop"
    install -Dm644 "$HERE/$APP_ID.svg" "$share/icons/hicolor/scalable/apps/$APP_ID.svg"
    install -Dm644 "$HERE/$APP_ID.metainfo.xml" "$share/metainfo/$APP_ID.metainfo.xml"
}

# ---------------------------------------------------------------- .tar.gz
build_tar() {
    need_bundle
    log "Portable .tar.gz"
    local stage="$BUILD/tar/$NAME-$VERSION"
    rm -rf "$BUILD/tar" && mkdir -p "$stage"
    cp -a "$BUNDLE" "$stage/app"
    install_desktop_files "$stage/share"
    install -m 755 "$HERE/tar/install.sh" "$stage/install.sh"
    install -m 755 "$HERE/tar/uninstall.sh" "$stage/uninstall.sh"
    install -m 644 "$HERE/tar/README.txt" "$stage/README.txt"
    mkdir -p "$DIST"
    fix_permissions "$stage"
    tar -C "$BUILD/tar" --owner=0 --group=0 -czf "$DIST/$NAME-$VERSION-$ARCH.tar.gz" "$NAME-$VERSION"
    chmod 644 "$DIST/$NAME-$VERSION-$ARCH.tar.gz"
    echo "$DIST/$NAME-$VERSION-$ARCH.tar.gz"
}

# ---------------------------------------------------------------- .deb
build_deb() {
    need_bundle
    log ".deb package"
    local root="$BUILD/deb/root"
    rm -rf "$BUILD/deb" && mkdir -p "$root/DEBIAN" "$root/opt" "$root/usr/bin"
    cp -a "$BUNDLE" "$root/opt/$NAME"
    ln -s "/opt/$NAME/tapo-c200" "$root/usr/bin/tapo-c200"
    install_desktop_files "$root/usr/share"
    install -Dm644 "$HERE/deb/copyright" "$root/usr/share/doc/$NAME/copyright"
    local size
    size="$(du -sk --exclude=DEBIAN "$root" | cut -f1)"
    sed -e "s/@VERSION@/$VERSION/" -e "s/@SIZE@/$size/" "$HERE/deb/control" > "$root/DEBIAN/control"
    fix_permissions "$root"
    mkdir -p "$DIST"
    fakeroot dpkg-deb --root-owner-group -Zxz --build "$root" "$DIST/${NAME}_${VERSION}_amd64.deb" >/dev/null
    echo "$DIST/${NAME}_${VERSION}_amd64.deb"
}

# ---------------------------------------------------------------- AppImage
appimagetool() {
    local tool="$BUILD/tools/appimagetool-x86_64.AppImage"
    if [ ! -x "$tool" ]; then
        mkdir -p "$BUILD/tools"
        curl -fL --retry 3 -o "$tool" \
            "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage"
        chmod +x "$tool"
    fi
    APPIMAGE_EXTRACT_AND_RUN=1 ARCH="$ARCH" "$tool" "$@"
}

build_appimage() {
    need_bundle
    log "AppImage"
    local appdir="$BUILD/AppDir"
    rm -rf "$appdir" && mkdir -p "$appdir/usr/lib"
    cp -a "$BUNDLE" "$appdir/usr/lib/$NAME"
    install_desktop_files "$appdir/usr/share"
    cp "$HERE/$APP_ID.desktop" "$appdir/$APP_ID.desktop"
    cp "$HERE/$APP_ID.svg" "$appdir/$APP_ID.svg"
    # .DirIcon must be a PNG (file managers use it as the AppImage thumbnail).
    QT_QPA_PLATFORM=offscreen "$ROOT/.venv/bin/python" - "$HERE/$APP_ID.svg" "$appdir/.DirIcon" <<'PY'
import sys

from PySide6.QtGui import QGuiApplication, QIcon

app = QGuiApplication([])
assert QIcon(sys.argv[1]).pixmap(256, 256).save(sys.argv[2], "PNG")
PY
    install -m 755 "$HERE/appimage/AppRun" "$appdir/AppRun"
    mkdir -p "$DIST"
    appimagetool --no-appstream "$appdir" "$DIST/Tapo_C200-$VERSION-$ARCH.AppImage"
    echo "$DIST/Tapo_C200-$VERSION-$ARCH.AppImage"
}

# ---------------------------------------------------------------- Flatpak
build_flatpak() {
    need_bundle
    log "Flatpak bundle (org.freedesktop.Platform $FLATPAK_RUNTIME_VERSION)"
    local dir="$BUILD/flatpak/app" repo="$BUILD/flatpak/repo"
    rm -rf "$BUILD/flatpak" && mkdir -p "$BUILD/flatpak"
    # The bundle is prebuilt, so the runtime itself is enough as "SDK" (nothing is compiled).
    flatpak build-init "$dir" "$APP_ID" \
        "org.freedesktop.Platform" "org.freedesktop.Platform" "$FLATPAK_RUNTIME_VERSION"
    mkdir -p "$dir/files/lib"
    cp -a "$BUNDLE" "$dir/files/lib/$NAME"
    mkdir -p "$dir/files/bin"
    ln -s "../lib/$NAME/tapo-c200" "$dir/files/bin/tapo-c200"
    install_desktop_files "$dir/files/share"
    flatpak build-finish "$dir" \
        --command=tapo-c200 \
        --share=network --share=ipc \
        --socket=x11 --socket=wayland --socket=pulseaudio --device=dri \
        --filesystem=xdg-pictures --filesystem=xdg-videos \
        --talk-name=org.freedesktop.Notifications \
        --talk-name=org.freedesktop.secrets \
        --talk-name=org.kde.StatusNotifierWatcher --own-name=org.kde.* >/dev/null
    flatpak build-export "$repo" "$dir" stable >/dev/null
    mkdir -p "$DIST"
    flatpak build-bundle --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo \
        "$repo" "$DIST/$NAME-$VERSION-$ARCH.flatpak" "$APP_ID" stable
    echo "$DIST/$NAME-$VERSION-$ARCH.flatpak"
}

# ---------------------------------------------------------------- main
targets=("$@")
[ ${#targets[@]} -eq 0 ] && targets=(all)
for target in "${targets[@]}"; do
    case "$target" in
        all) build_bundle; build_tar; build_deb; build_appimage; build_flatpak ;;
        bundle) build_bundle ;;
        tar) build_tar ;;
        deb) build_deb ;;
        appimage) build_appimage ;;
        flatpak) build_flatpak ;;
        *) echo "unknown target: $target" >&2; exit 2 ;;
    esac
done
log "Done"
ls -lh "$DIST" 2>/dev/null || true
