# PyInstaller spec: builds a self-contained one-folder bundle of the app.
# Run through packaging/build.sh (it adds the bundled ffmpeg afterwards).
from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_data_files, collect_dynamic_libs, collect_submodules, copy_metadata,
)

ROOT = Path(SPECPATH).parent
SRC = ROOT / "src"
DATA = SRC / "tapo_c200" / "data"

datas = [
    (str(DATA / "models" / "yamnet.tflite"), "tapo_c200/data/models"),
    (str(DATA / "icon.svg"), "tapo_c200/data"),
    (str(DATA / "sounds" / "alert.wav"), "tapo_c200/data/sounds"),
    (str(DATA / "sounds" / "chime.wav"), "tapo_c200/data/sounds"),
]
datas += copy_metadata("keyring")          # keyring finds its backends through entry points
datas += collect_data_files("ai_edge_litert")

hiddenimports = (
    collect_submodules("keyring.backends")
    + collect_submodules("ai_edge_litert")
    + ["secretstorage", "jeepney"]
)

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(SRC)],
    binaries=collect_dynamic_libs("ai_edge_litert"),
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
# Libraries every Linux desktop already provides. Shipping the build machine's copies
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
)
# Qt plugins the app never uses (GTK theme integration pulls in all of GTK).
UNUSED_QT_PLUGINS = (
    "platformthemes/libqgtk3", "platforminputcontexts/libqtvirtualkeyboard",
    "egldeviceintegrations/", "platforms/libqeglfs", "platforms/libqlinuxfb",
    "platforms/libqvnc", "platforms/libqvkkhrdisplay", "platforms/libqminimal",
)


def _keep(entry):
    dest = entry[0].replace("\\", "/")
    name = dest.rsplit("/", 1)[-1]
    if "/" not in dest and name.startswith(SYSTEM_LIBS):
        return False
    return not any(plugin in dest for plugin in UNUSED_QT_PLUGINS)


a.binaries = [entry for entry in a.binaries if _keep(entry)]
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="tapo-c200",
    console=False,
    strip=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="tapo-c200", strip=False, upx=False)
