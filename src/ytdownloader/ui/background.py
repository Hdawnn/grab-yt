"""Installs and updates the external tools in the background."""

from __future__ import annotations

import contextlib
import threading

from PySide6.QtCore import QObject, Signal

from ..core.engine import Engine, EngineError
from ..core.media import quick_details


class QuickDetails(QObject):
    """Names a video while yt-dlp is still at work; without an answer, nothing happens."""

    found = Signal(object)

    def fetch(self, url: str) -> None:
        def work() -> None:
            # The window may close in the meantime, leaving the signal without a receiver.
            with contextlib.suppress(EngineError, RuntimeError):
                self.found.emit(quick_details(url))

        threading.Thread(target=work, daemon=True).start()


class EngineInstaller(QObject):
    progress = Signal(str, float)  # tool, fraction (negative when the size is unknown)
    finished = Signal(list)  # tools that changed
    failed = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.busy = False

    def start(self, engine: Engine, names: list[str]) -> None:
        if self.busy:
            return
        self.busy = True

        def report(name: str, received: int, total: int) -> None:
            self.progress.emit(name, received / total if total else -1.0)

        def work() -> None:
            # The window may close during the task, leaving the signals without a receiver.
            with contextlib.suppress(RuntimeError):
                try:
                    changed = engine.install(names, report)
                except (EngineError, OSError) as error:
                    self.busy = False
                    self.failed.emit(str(error))
                else:
                    self.busy = False
                    self.finished.emit(changed)

        threading.Thread(target=work, daemon=True).start()
