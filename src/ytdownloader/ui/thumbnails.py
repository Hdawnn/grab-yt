"""Video thumbnails: fetched in the background, only when they become visible."""

from __future__ import annotations

import contextlib
import http.client
import queue
import threading
import time
from collections import OrderedDict
from functools import cached_property

from PySide6.QtCore import QBuffer, QByteArray, QObject, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QImageReader,
    QPainter,
    QPainterPath,
    QPalette,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import QWidget

from ..core.engine import EngineError, open_url
from .motion import Motion

_MAX_BYTES = 8 << 20
_MAX_SIZE = QSize(640, 640)
_KEPT = 200
_RETRY_AFTER = 60.0
_RADIUS = 4


def fetch(url: str) -> QImage:
    """Return a null image when there is nothing usable at this address."""
    try:
        with open_url(url, timeout=10) as response:
            data = response.read(_MAX_BYTES)
    except (EngineError, OSError, ValueError, http.client.HTTPException):
        return QImage()
    return decode(data)


def decode(data: bytes) -> QImage:
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    reader = QImageReader(buffer)
    size = reader.size()
    if size.width() > _MAX_SIZE.width() or size.height() > _MAX_SIZE.height():
        reader.setScaledSize(size.scaled(_MAX_SIZE, Qt.AspectRatioMode.KeepAspectRatio))
    return reader.read()


class ThumbnailLoader(QObject):
    """Shared by every view; `loaded` tells them to draw themselves again."""

    loaded = Signal(str)
    _fetched = Signal(str, QImage)  # from a worker thread to the interface thread

    def __init__(self, parent: QObject | None = None, workers: int = 4) -> None:
        super().__init__(parent)
        self._images: OrderedDict[str, QPixmap] = OrderedDict()
        self._pending: set[str] = set()
        self._failed: dict[str, float] = {}
        # Last in, first out: after a quick scroll, what is on screen comes first.
        self._requests: queue.LifoQueue[str] = queue.LifoQueue()
        self._workers = workers
        self._started = False
        self._fetched.connect(self._on_fetched)

    def get(self, *urls: str) -> QPixmap | None:
        """Return the first image available, and request the ones preferred to it."""
        for url in filter(None, urls):
            if url in self._images:
                self._images.move_to_end(url)
                return self._images[url]
            self._request(url)
        return None

    def _request(self, url: str) -> None:
        if url in self._pending or time.monotonic() < self._failed.get(url, 0):
            return
        if not self._started:
            self._started = True
            for _ in range(self._workers):
                threading.Thread(target=self._work, daemon=True).start()
        self._pending.add(url)
        self._requests.put(url)

    def _work(self) -> None:
        # The window may close during a download, leaving the signal without a receiver.
        with contextlib.suppress(RuntimeError):
            while True:
                url = self._requests.get()
                self._fetched.emit(url, fetch(url))

    def _on_fetched(self, url: str, image: QImage) -> None:
        self._pending.discard(url)
        if image.isNull():
            self._failed[url] = time.monotonic() + _RETRY_AFTER
            return
        self._images[url] = QPixmap.fromImage(image)
        while len(self._images) > _KEPT:
            self._images.popitem(last=False)
        self.loaded.emit(url)


class Thumbnail(QWidget):
    """A 16:9 picture with the duration in its corner."""

    clicked = Signal()

    def __init__(self, loader: ThumbnailLoader, width: int) -> None:
        super().__init__()
        self._loader = loader
        self._urls: tuple[str, ...] = ()
        self._badge = ""
        self._playable = False
        self._drawn: QPixmap | None = None
        self._replaced: QPixmap | None = None  # under the new picture while it appears
        self._opacity = 1.0
        self.set_width(width)
        loader.loaded.connect(self._on_loaded)

    @cached_property
    def _fade(self) -> Motion:
        return Motion(self, self._set_opacity, 200)

    def set_width(self, width: int) -> None:
        self.setFixedSize(width, width * 9 // 16)

    def show_picture(self, *urls: str, badge: str = "") -> None:
        """Show the first address that works, in order of preference."""
        self._badge = badge
        if urls != self._urls:
            self._urls = urls
            self._change()
        self.update()

    def set_playable(self, playable: bool) -> None:
        if playable != self._playable:
            self._playable = playable
            if playable:
                self.setCursor(Qt.CursorShape.PointingHandCursor)
            else:
                self.unsetCursor()
            self.update()

    def _on_loaded(self, url: str) -> None:
        if url in self._urls:
            self._change()

    def _change(self) -> None:
        if self.isVisible():
            self._replaced = self._drawn
            self._fade.run(0.0, 1.0)

    def _set_opacity(self, opacity: float) -> None:
        self._opacity = opacity
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        area, palette = QRectF(self.rect()), self.palette()
        self._drawn = self._loader.get(*self._urls)
        if self._opacity < 1 and self._drawn is not self._replaced:
            draw_thumbnail(painter, area, self._replaced, "", palette)
            painter.setOpacity(self._opacity)
        draw_thumbnail(painter, area, self._drawn, self._badge, palette)
        painter.setOpacity(1)
        if self._playable and self.underMouse():
            _draw_play(painter, area)

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        inside = self.rect().contains(event.position().toPoint())
        if self._playable and inside and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()


def draw_thumbnail(
    painter: QPainter, area: QRectF, picture: QPixmap | None, badge: str, palette: QPalette
) -> None:
    painter.save()
    painter.setRenderHints(
        QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
    )
    frame = QPainterPath()
    frame.addRoundedRect(area, _RADIUS, _RADIUS)
    if picture is None:
        _draw_placeholder(painter, area, frame, palette)
    else:
        painter.setClipPath(frame)
        # Fill the frame and crop what sticks out, as video sites do.
        size = QSize(picture.size()).scaled(
            area.size().toSize(), Qt.AspectRatioMode.KeepAspectRatioByExpanding
        )
        target = QRectF(0, 0, size.width(), size.height())
        target.moveCenter(area.center())
        painter.drawPixmap(target, picture, QRectF(picture.rect()))
    if badge:
        _draw_badge(painter, area, badge)
    painter.restore()


def _draw_placeholder(
    painter: QPainter, area: QRectF, frame: QPainterPath, palette: QPalette
) -> None:
    painter.fillPath(frame, palette.color(QPalette.ColorRole.Mid))
    color = palette.color(QPalette.ColorRole.PlaceholderText)
    color.setAlpha(110)
    scale = area.height() * 0.42 / 200
    painter.save()
    painter.translate(area.center())
    painter.scale(scale, scale)
    painter.translate(-128, -128)
    painter.fillPath(_logo(), color)
    painter.restore()


def _logo() -> QPainterPath:
    """The disc of packaging/icon.svg."""
    path = QPainterPath(QPointF(219.65, 88))
    path.arcTo(QRectF(28, 28, 200, 200), 23.58, 342.16)
    for x, y in ((165, 118), (128, 178), (74, 88)):
        path.lineTo(x, y)
    path.closeSubpath()
    return path


class Logo(QWidget):
    """The disc, in the color of the text."""

    def __init__(self, size: int) -> None:
        super().__init__()
        self.setFixedSize(size, size)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(self.width() / 200, self.height() / 200)
        painter.translate(-28, -28)
        painter.fillPath(_logo(), self.palette().color(QPalette.ColorRole.WindowText))


def _draw_badge(painter: QPainter, area: QRectF, text: str) -> None:
    font = painter.font()
    font.setPixelSize(11)
    font.setWeight(QFont.Weight.DemiBold)
    painter.setFont(font)
    width = painter.fontMetrics().horizontalAdvance(text) + 8
    badge = QRectF(area.right() - width - 5, area.bottom() - 22, width, 17)
    path = QPainterPath()
    path.addRoundedRect(badge, 3, 3)
    painter.fillPath(path, QColor(10, 10, 11, 215))
    painter.setPen(QColor("#ffffff"))
    painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)


def _draw_play(painter: QPainter, area: QRectF) -> None:
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(10, 10, 11, 200))
    center = area.center()
    painter.drawEllipse(center, 18, 18)
    painter.setBrush(QColor("#ffffff"))
    points = [QPointF(-5, -8), QPointF(-5, 8), QPointF(9, 0)]
    painter.drawPolygon(QPolygonF([center + point for point in points]))
