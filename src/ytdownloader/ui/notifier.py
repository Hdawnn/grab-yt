"""System notification shown when downloads end while the user is elsewhere."""

from __future__ import annotations

import shutil
import subprocess
import sys

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from .. import APP_NAME
from ..core.engine import child_environment
from .downloads import Job, State


def summary(jobs: list[Job]) -> tuple[str, str]:
    """Title and text of the notification."""
    failed = sum(job.state is State.FAILED for job in jobs)
    if len(jobs) == 1:
        return ("Download failed" if failed else "Download finished"), jobs[0].title
    text = f"{len(jobs) - failed} finished"
    return "Downloads finished", f"{text}, {failed} failed" if failed else text


class Notifier(QObject):
    clicked = Signal()

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self._tray = QSystemTrayIcon(QApplication.windowIcon(), self)
        self._tray.setToolTip(APP_NAME)
        self._tray.messageClicked.connect(self.clicked)
        self._tray.activated.connect(self.clicked)

    def show(self, title: str, text: str) -> None:
        if sys.platform != "win32" and (tool := shutil.which("notify-send")):
            subprocess.Popen(
                [tool, "--app-name", APP_NAME, "--", title, text],
                env=child_environment(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            self._tray.show()  # the message belongs to the icon and disappears with it
            self._tray.showMessage(title, text, QApplication.windowIcon())

    def dismiss(self) -> None:
        self._tray.hide()
