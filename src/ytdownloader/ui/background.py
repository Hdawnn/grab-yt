"""Tâches réseau en arrière-plan : outils et miniatures."""

from __future__ import annotations

import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, Signal

from ..core.engine import Engine, EngineError, open_url

_MAX_THUMBNAIL = 5 << 20


def _run(target: Callable[[], None]) -> None:
    def guarded() -> None:
        try:
            target()
        except RuntimeError:
            # La fenêtre a été fermée pendant la tâche : le signal n'a plus de destinataire.
            return

    threading.Thread(target=guarded, daemon=True).start()


class EngineInstaller(QObject):
    progress = Signal(str, float)  # outil, fraction (négative si taille inconnue)
    finished = Signal(list)  # outils modifiés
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
            try:
                changed = engine.install(names, report)
            except (EngineError, OSError) as error:
                self.busy = False
                self.failed.emit(str(error))
            else:
                self.busy = False
                self.finished.emit(changed)

        _run(work)


class ThumbnailLoader(QObject):
    loaded = Signal(str, bytes)

    def load(self, url: str) -> None:
        def work() -> None:
            try:
                with open_url(url, timeout=10) as response:
                    data = response.read(_MAX_THUMBNAIL)
            except (OSError, EngineError, ValueError):
                return  # une miniature absente n'empêche rien
            self.loaded.emit(url, data)

        _run(work)
