"""Short animations: they show what changes, and never delay it."""

from __future__ import annotations

import ctypes
import sys
from collections.abc import Callable

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QVariantAnimation
from PySide6.QtWidgets import QAbstractScrollArea, QApplication

_DURATION = 160  # milliseconds
_NOTCH = 120  # what one step of a mouse wheel is worth


def wanted() -> bool:
    """Follow the "Animation effects" setting of Windows."""
    if sys.platform != "win32":
        return True
    shown = ctypes.c_int(1)
    client_area_animation = 0x1042  # SPI_GETCLIENTAREAANIMATION
    ctypes.windll.user32.SystemParametersInfoW(client_area_animation, 0, ctypes.byref(shown), 0)
    return bool(shown.value)


class Motion(QVariantAnimation):
    """Leads a value to its target, quickly at first and then gently."""

    def __init__(
        self, parent: QObject, update: Callable[[object], None], duration: int = _DURATION
    ) -> None:
        super().__init__(parent)
        self._duration = duration
        self.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.valueChanged.connect(update)

    @property
    def running(self) -> bool:
        return self.state() is QVariantAnimation.State.Running

    def run(self, start: float, end: float) -> None:
        self.stop()
        self.setDuration(self._duration if wanted() else 0)
        self.setStartValue(start)
        self.setEndValue(end)
        self.start()


class WheelGlide(QObject):
    """Makes the steps of a mouse wheel smooth; touchpads already are."""

    def __init__(self, area: QAbstractScrollArea) -> None:
        super().__init__(area)
        self._bar = area.verticalScrollBar()
        self._motion = Motion(self, self._scroll)
        self._bar.sliderPressed.connect(self._motion.stop)
        area.viewport().installEventFilter(self)

    def _scroll(self, value: int) -> None:
        self._bar.setValue(value)

    def eventFilter(self, _watched: QObject, event: QEvent) -> bool:
        if event.type() != QEvent.Type.Wheel:
            return False
        turn = event.angleDelta().y()
        if not turn or turn % _NOTCH or not event.pixelDelta().isNull() or event.modifiers():
            return False
        start = self._motion.endValue() if self._motion.running else self._bar.value()
        step = self._bar.singleStep() * QApplication.wheelScrollLines()
        end = start - turn // _NOTCH * step
        end = min(max(end, self._bar.minimum()), self._bar.maximum())
        if end != start:
            self._motion.run(self._bar.value(), end)
        return True
