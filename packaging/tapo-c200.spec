# PyInstaller spec: a self-contained one-folder bundle of the app, on Linux, Windows and macOS.
# Run it through packaging/build.sh, build-windows.sh or build-macos.sh.
#
# TAPO_FFMPEG_BINARY: ffmpeg to put in the bundle's bin/ folder (Windows, macOS; the Linux
#                     script adds it after PyInstaller).
# TAPO_ICON:          .ico (Windows) or .icns (macOS) application icon.
import os
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_data_files, collect_dynamic_libs, collect_submodules, copy_metadata,
)

ROOT = Path(SPECPATH).parent
SRC = ROOT / "src"
DATA = SRC / "tapo_c200" / "data"
INIT = (SRC / "tapo_c200" / "__init__.py").read_text()
VERSION = re.search(r'__version__ = "(.+)"', INIT).group(1)
APP_ID = re.search(r'APP_ID = "(.+)"', INIT).group(1)

LINUX = sys.platform.startswith("linux")
WINDOWS = sys.platform == "win32"
MACOS = sys.platform == "darwin"

datas = [
    (str(DATA / "models" / "yamnet.tflite"), "tapo_c200/data/models"),
    (str(DATA / "icon.svg"), "tapo_c200/data"),
    (str(DATA / "sounds" / "alert.wav"), "tapo_c200/data/sounds"),
    (str(DATA / "sounds" / "chime.wav"), "tapo_c200/data/sounds"),
]
datas += copy_metadata("keyring")          # keyring finds its backends through entry points

hiddenimports = collect_submodules("keyring.backends")
if LINUX:
    hiddenimports += ["secretstorage", "jeepney"]
if WINDOWS:
    hiddenimports += collect_submodules("win32ctypes")  # keyring's Windows Credential Manager

binaries = []
try:  # LiteRT has no build for Intel Macs: crying detection is off there.
    datas += collect_data_files("ai_edge_litert")
    hiddenimports += collect_submodules("ai_edge_litert")
    binaries += collect_dynamic_libs("ai_edge_litert")
except Exception:
    if not (MACOS and os.uname().machine == "x86_64"):
        raise

ffmpeg = os.environ.get("TAPO_FFMPEG_BINARY")
if ffmpeg:
    binaries.append((ffmpeg, "bin"))
    # Licenses ship inside the bundle (the Linux script copies them next to it instead).
    datas += [
        (str(ROOT / "LICENSE"), "licenses"),
        (str(ROOT / "packaging" / "THIRD-PARTY.md"), "licenses"),
        (str(Path(ffmpeg).parent.parent / "COPYING.LGPLv2.1"), "licenses/ffmpeg"),
    ]

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(SRC)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=[
        "tkinter", "matplotlib", "IPython", "pytest",
        "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtQml",
        "PySide6.QtQuick", "PySide6.Qt3DCore", "PySide6.QtCharts", "PySide6.QtDataVisualization",
        "PySide6.QtPdf", "PySide6.QtBluetooth", "PySide6.QtSql", "PySide6.QtTest",
    ],
    noarchive=False,
)
# Linux: libraries every desktop already provides. Shipping the build machine's copies
# (pulled in by Qt plugins) causes conflicts on other distributions, so leave them out,
# following the AppImage exclude list. Less common ones stay bundled: libxcb-cursor,
# Kerberos (QtNetwork) and libva (Qt Multimedia's ffmpeg; missing on minimal installs).
SYSTEM_LIBS = (
    "libgtk-3", "libgdk-3", "libgdk_pixbuf", "libatk", "libatspi", "libpango", "libcairo",
    "libepoxy", "libharfbuzz", "libfontconfig", "libfreetype", "libX11.", "libX11-xcb",
    "libxcb.so", "libXau", "libXdmcp", "libdbus-1", "libsystemd", "libgcc_s", "libstdc++",
    "libz.so", "libexpat", "libglib-2.0", "libgobject-2.0", "libgio-2.0", "libgmodule-2.0",
    "libgthread-2.0", "libgbm", "libdrm", "libpulse", "libasyncns", "libsndfile", "libFLAC",
    "libogg", "libvorbis", "libopus", "libmp3lame", "libmpg123", "libselinux", "libmount",
    "libblkid", "libapparmor", "libcap.so", "libgcrypt", "libgpg-error", "libthai", "libdatrie",
    "libfribidi", "libgraphite2", "libpixman", "libpng16", "libbrotli", "libpcre2",
    "libreadline", "libtinfo", "liblz4", "liblzma", "libzstd", "libbz2", "libbsd", "libmd.so",
) if LINUX else ()
# Qt plugins the app never uses (GTK theme integration pulls in all of GTK).
UNUSED_QT_PLUGINS = (
    "platformthemes/libqgtk3", "platforminputcontexts/libqtvirtualkeyboard",
    "egldeviceintegrations/", "platforms/libqeglfs", "platforms/libqlinuxfb",
    "platforms/libqvnc", "platforms/libqvkkhrdisplay", "platforms/libqminimal",
    "platforms/qminimal", "platforms/qdirect2d",
)


def _keep(entry):
    dest = entry[0].replace("\\", "/")
    name = dest.rsplit("/", 1)[-1]
    if "/" not in dest and name.startswith(SYSTEM_LIBS):
        return False
    return not any(plugin in dest for plugin in UNUSED_QT_PLUGINS)


a.binaries = [entry for entry in a.binaries if _keep(entry)]
icon = os.environ.get("TAPO_ICON")
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="tapo-c200",
    console=False,
    strip=False,
    upx=False,
    icon=icon if icon and not LINUX else None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="tapo-c200", strip=False, upx=False)

if MACOS:
    app = BUNDLE(
        coll,
        name="Tapo C200.app",
        icon=icon,
        bundle_identifier=APP_ID,
        version=VERSION,
        info_plist={
            "CFBundleName": "Tapo C200",
            "CFBundleDisplayName": "Tapo C200",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "LSMinimumSystemVersion": "14.0",  # PySide6 6.12
            "LSApplicationCategoryType": "public.app-category.utilities",
            "NSHighResolutionCapable": True,
            "NSHumanReadableCopyright": "MIT License",
            # macOS 15+ asks before an app talks to devices on the local network.
            "NSLocalNetworkUsageDescription": (
                "Tapo C200 connects to your camera on the local network to show its video "
                "and control it."
            ),
        },
    )
