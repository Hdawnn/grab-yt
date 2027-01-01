"""Picks a color with the mouse: a square of shades above a bar of hues."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout, QWidget

_KEYS = {
    Qt.Key.Key_Left: (-0.01, 0),
    Qt.Key.Key_Right: (0.01, 0),
    Qt.Key.Key_Up: (0, -0.01),
    Qt.Key.Key_Down: (0, 0.01),
}


class _Pad(QWidget):
    """An area where a handle follows the mouse; positions go from 0 to 1."""

    moved = Signal(float, float)

    def __init__(self, width: int, height: int, name: str) -> None:
        super().__init__()
        self.setFixedSize(width, height)
        self.setAccessibleName(name)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.x = self.y = 0.0
        self.hue = 0.0

    def place(self, x: float, y: float, hue: float) -> None:
        self.x, self.y, self.hue = x, y, hue
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._follow(event.position())

    mouseMoveEvent = mousePressEvent

    def keyPressEvent(self, event) -> None:
        if event.key() not in _KEYS:
            super().keyPressEvent(event)
            return
        x, y = _KEYS[event.key()]
        self.moved.emit(_limit(self.x + x), _limit(self.y + y))

    def _follow(self, position: QPointF) -> None:
        self.moved.emit(_limit(position.x() / self.width()), _limit(position.y() / self.height()))

    def _handle(self, painter: QPainter, center: QPointF, color: QColor) -> None:
        painter.setClipping(False)
        painter.setBrush(color)
        # Two rings, visible on any color.
        painter.setPen(QPen(QColor(0, 0, 0, 150), 4 if self.hasFocus() else 3.5))
        painter.drawEllipse(center, 7, 7)
        painter.setPen(QPen(QColor("#ffffff"), 2))
        painter.drawEllipse(center, 7, 7)

    def _inside(self, position: float, length: int) -> float:
        return min(max(position * length, 9), length - 9)


class _Shades(_Pad):
    """Saturation from left to right, brightness from bottom to top."""

    def paintEvent(self, _event) -> None:
        painter = _painter(self, 4)
        area = QRectF(self.rect())
        painter.fillRect(area, QColor.fromHsvF(self.hue, 1, 1))
        white = QLinearGradient(area.topLeft(), area.topRight())
        white.setColorAt(0, QColor(255, 255, 255))
        white.setColorAt(1, QColor(255, 255, 255, 0))
        painter.fillRect(area, white)
        black = QLinearGradient(area.topLeft(), area.bottomLeft())
        black.setColorAt(0, QColor(0, 0, 0, 0))
        black.setColorAt(1, QColor(0, 0, 0))
        painter.fillRect(area, black)
        center = QPointF(self._inside(self.x, self.width()), self._inside(self.y, self.height()))
        self._handle(painter, center, QColor.fromHsvF(self.hue, self.x, 1 - self.y))


class _Hues(_Pad):
    def paintEvent(self, _event) -> None:
        painter = _painter(self, self.height() / 2)
        area = QRectF(self.rect())
        rainbow = QLinearGradient(area.topLeft(), area.topRight())
        for step in range(7):
            rainbow.setColorAt(step / 6, QColor.fromHsvF(step / 6 % 1, 1, 1))
        painter.fillRect(area, rainbow)
        center = QPointF(self._inside(self.x, self.width()), area.center().y())
        self._handle(painter, center, QColor.fromHsvF(self.hue, 1, 1))


class ColorPicker(QFrame):
    """Opens under a button and announces each color the handle goes through."""

    picked = Signal(str)

    def __init__(self, color: str, default: str, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("popup")
        self._hsv = (0.0, 0.0, 0.0)
        self.shades = _Shades(300, 190, "Shade")
        self.shades.moved.connect(lambda x, y: self._pick(self._hsv[0], x, 1 - y))
        self.hues = _Hues(300, 18, "Hue")
        self.hues.moved.connect(lambda x, _y: self._pick_hue(x))
        self.code = QLineEdit()
        self.code.setAccessibleName("Color code")
        self.code.setMaxLength(7)
        self.code.setFixedWidth(100)
        self.code.textEdited.connect(self._on_typed)
        self.reset = QPushButton("Back to dark")
        self.reset.clicked.connect(lambda: self._choose(default))
        bottom = QHBoxLayout()
        bottom.addWidget(self.code)
        bottom.addStretch()
        bottom.addWidget(self.reset)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)
        layout.addWidget(self.shades)
        layout.addWidget(self.hues)
        layout.addLayout(bottom)
        self.set_color(color)

    def color(self) -> str:
        return QColor.fromHsvF(*self._hsv).name()

    def set_color(self, color: str) -> None:
        hue, saturation, value, _ = QColor(color).getHsvF()
        # A gray has no hue: keep the one of the bar.
        self._hsv = (hue if hue >= 0 else self._hsv[0], saturation, value)
        self._refresh()

    def _choose(self, color: str) -> None:
        self.set_color(color)
        self.picked.emit(self.color())

    def _pick(self, hue: float, saturation: float, value: float) -> None:
        self._hsv = (hue, saturation, value)
        self._refresh()
        self.picked.emit(self.color())

    def _pick_hue(self, hue: float) -> None:
        """On a gray or a black, the bar alone would change nothing: show the hue at once."""
        _, saturation, value = self._hsv
        if saturation < 0.15 or value < 0.15:
            saturation, value = max(saturation, 0.5), max(value, 0.23)
        self._pick(hue, saturation, value)

    def _on_typed(self, text: str) -> None:
        code = text.strip().removeprefix("#")
        if len(code) == 6 and QColor.isValidColorName(f"#{code}"):
            self._choose(f"#{code}")

    def _refresh(self) -> None:
        hue, saturation, value = self._hsv
        self.shades.place(saturation, 1 - value, hue)
        self.hues.place(hue, 0, hue)
        if not self.code.hasFocus():
            self.code.setText(self.color().upper())


def _limit(position: float) -> float:
    return min(max(position, 0.0), 1.0)


def _painter(widget: QWidget, radius: float) -> QPainter:
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(widget.rect()), radius, radius)
    painter.setClipPath(shape)
    return painter
