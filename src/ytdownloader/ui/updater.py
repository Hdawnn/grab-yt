"""Looks for new versions of the app and downloads them in the background."""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from .. import __version__
from ..core.engine import EngineError
from ..core.updates import Update, fetch_update, find_update


class Updater(QObject):
    available = Signal(str)  # the new version
    progress = Signal(float)
    ready = Signal()
    failed = Signal(str)

    def __init__(self, file: str | None, folder: Path, parent: QObject | None = None) -> None:
        """`file` comes from `updatable_file`: without it, nothing is ever looked up."""
        super().__init__(parent)
        self._file, self._folder = file, folder
        self._busy = False
        self.update: Update | None = None
        self.path: Path | None = None  # set once the new version is downloaded and checked

    def check(self) -> None:
        """Stay quiet about failures: the next check will do."""
        if self._file is None or self.update:
            return

        def work() -> Callable[[], None] | None:
            try:
                self.update = find_update(__version__, self._file)
            except (EngineError, OSError):
                return None
            return self.update and (lambda: self.available.emit(self.update.version))

        self._run(work)

    def fetch(self) -> None:
        def work() -> Callable[[], None]:
            try:
                self.path = fetch_update(self.update, self._folder, self._report)
            except (EngineError, OSError) as error:
                message = str(error)
                return lambda: self.failed.emit(message)
            return self.ready.emit

        self._run(work)

    def _report(self, received: int, total: int) -> None:
        self.progress.emit(received / total if total else 0.0)

    def _run(self, work: Callable[[], Callable[[], None] | None]) -> None:
        """Do the work in a thread, then call what it returns to announce the result."""
        if self._busy:
            return
        self._busy = True

        def guarded() -> None:
            # The window may close in the meantime, leaving the signals without a receiver.
            with contextlib.suppress(RuntimeError):
                announce = None
                try:
                    announce = work()
                finally:
                    self._busy = False  # first, as the answer may be to start again
                if announce:
                    announce()

        threading.Thread(target=guarded, daemon=True).start()
