"""Render the SVG app icon into the formats other platforms need, with Qt only.

    python packaging/make_icon.py icon.svg out.png|out.ico|out.icns [size]

.ico (Windows) and .icns (macOS) hold PNG images, which both formats accept.
"""

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QSize
from PySide6.QtGui import QGuiApplication, QIcon

ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
# icns element types that take PNG data, with their pixel size.
ICNS_TYPES = (
    (b"icp4", 16), (b"icp5", 32), (b"icp6", 64), (b"ic07", 128), (b"ic08", 256),
    (b"ic09", 512), (b"ic10", 1024), (b"ic11", 32), (b"ic12", 64), (b"ic13", 256), (b"ic14", 512),
)  # fmt: skip


def png(icon: QIcon, size: int) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not icon.pixmap(QSize(size, size)).toImage().save(buffer, "PNG"):
        raise RuntimeError(f"cannot render the icon at {size} px")
    return bytes(buffer.data().data())


def ico(icon: QIcon) -> bytes:
    images = [png(icon, size) for size in ICO_SIZES]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries = b""
    for size, data in zip(ICO_SIZES, images, strict=True):
        side = size % 256  # 0 means 256
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return header + entries + b"".join(images)


def icns(icon: QIcon) -> bytes:
    body = b""
    for kind, size in ICNS_TYPES:
        data = png(icon, size)
        body += kind + struct.pack(">I", len(data) + 8) + data
    return b"icns" + struct.pack(">I", len(body) + 8) + body


def main() -> None:
    source, target = Path(sys.argv[1]), Path(sys.argv[2])
    app = QGuiApplication(["make_icon", "-platform", "offscreen"])
    icon = QIcon(str(source))
    if icon.isNull():
        raise SystemExit(f"cannot load {source}")
    if target.suffix == ".ico":
        target.write_bytes(ico(icon))
    elif target.suffix == ".icns":
        target.write_bytes(icns(icon))
    else:
        target.write_bytes(png(icon, int(sys.argv[3]) if len(sys.argv) > 3 else 256))
    del app


if __name__ == "__main__":
    main()
