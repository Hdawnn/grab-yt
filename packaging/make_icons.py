"""Renders icon.svg into the app's icons: `python packaging/make_icons.py` (needs Pillow)."""

import io
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

SIZES = (256, 128, 64, 48, 40, 32, 24, 20, 16)  # each one is drawn, so small icons stay sharp
source = Path(__file__).with_name("icon.svg")
assets = Path(__file__).parent.parent / "src" / "ytdownloader" / "assets"


def draw(size: int) -> Image.Image:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(str(source)).render(painter)
    painter.end()
    buffer = QBuffer()
    image.save(buffer, "PNG")
    return Image.open(io.BytesIO(buffer.data().data()))


largest, *others = map(draw, SIZES)
largest.save(assets / "icon.png", optimize=True)
largest.save(
    assets / "icon.ico",
    sizes=[(size, size) for size in SIZES],
    append_images=others,
    bitmap_format="bmp",
)
