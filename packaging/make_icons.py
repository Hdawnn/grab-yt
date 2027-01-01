"""Renders icon.svg into the app's icons: `python packaging/make_icons.py` (needs Pillow)."""

import io
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, QByteArray, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

SIZES = (256, 128, 64, 48, 40, 32, 24, 20, 16)  # each one is drawn, so small icons stay sharp
source = Path(__file__).with_name("icon.svg")
assets = Path(__file__).parent.parent / "src" / "ytdownloader" / "assets"


MARK = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 13 13"><path fill="none"
stroke="{}" stroke-width="{}" d="{}"/></svg>"""
MARKS = {
    "check": (2, "M2.5 6.5l3 3 5-6"),
    "arrow": (1.6, "M2 4.5l4.5 4.5 4.5-4.5"),
    "up": (1.6, "M2 8.5l4.5-4.5 4.5 4.5"),
}


def draw(size: int, svg: bytes) -> Image.Image:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg)).render(painter)
    painter.end()
    buffer = QBuffer()
    image.save(buffer, "PNG")
    return Image.open(io.BytesIO(buffer.data().data()))


logo = source.read_bytes()
largest, *others = (draw(size, logo) for size in SIZES)
largest.save(assets / "icon.png", optimize=True)
largest.save(
    assets / "icon.ico",
    sizes=[(size, size) for size in SIZES],
    append_images=others,
    bitmap_format="bmp",
)
for name, shape in MARKS.items():
    for shade, color in (("light", "#ffffff"), ("dark", "#0a0a0b")):
        mark = draw(52, MARK.format(color, *shape).encode())
        mark.save(assets / f"{name}-{shade}.png", optimize=True)
