"""Exécution de yt-dlp dans des processus séparés, sans bloquer l'interface."""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
from collections import deque

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Signal

from ..core.engine import child_environment
from ..core.media import parse


def make_process(parent: QObject) -> QProcess:
    process = QProcess(parent)
    environment = QProcessEnvironment()
    for key, value in child_environment().items():
        environment.insert(key, value)
    process.setProcessEnvironment(environment)
    if sys.platform != "win32":
        # Groupe dédié : l'arrêt atteint aussi ffmpeg, lancé par yt-dlp.
        process.setUnixProcessParameters(QProcess.UnixProcessFlag.CreateNewSession)
    return process


def kill_tree(process: QProcess) -> None:
    pid = process.processId()
    if process.state() == QProcess.ProcessState.NotRunning or not pid:
        return
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            creationflags=subprocess.CREATE_NO_WINDOW,
            capture_output=True,
            check=False,
        )
    else:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(pid, signal.SIGKILL)
    process.kill()


class Analysis(QObject):
    """Récupère les métadonnées d'une vidéo, d'une playlist ou d'une recherche."""

    succeeded = Signal(object)  # Media | Collection
    failed = Signal(str)

    def __init__(self, command: list[str], parent: QObject) -> None:
        super().__init__(parent)
        self._cancelled = False
        self._process = make_process(self)
        self._process.finished.connect(self._on_finished)
        self._process.errorOccurred.connect(self._on_error)
        self._process.start(command[0], command[1:])

    def cancel(self) -> None:
        self._cancelled = True
        kill_tree(self._process)

    def wait(self) -> None:
        self._process.waitForFinished(3000)

    def _on_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart and not self._cancelled:
            self.failed.emit(self._process.errorString())

    def _on_finished(self) -> None:
        if self._cancelled:
            return
        output = bytes(self._process.readAllStandardOutput()).decode("utf-8", "replace")
        errors = bytes(self._process.readAllStandardError()).decode("utf-8", "replace")
        try:
            data = json.loads(output)
            if not isinstance(data, dict):
                raise ValueError("réponse vide")
        except ValueError:
            lines = [x for x in errors.splitlines() if x.startswith("ERROR:")]
            self.failed.emit((lines or errors.splitlines() or ["Aucune réponse"])[-1])
            return
        try:
            result = parse(data)
        except ValueError as error:
            self.failed.emit(str(error))
            return
        self.succeeded.emit(result)


class LineReader:
    """Découpe un flux d'octets en lignes complètes."""

    def __init__(self) -> None:
        self._buffer = b""
        self.log: deque[str] = deque(maxlen=300)

    def push(self, data: bytes) -> list[str]:
        *lines, self._buffer = (self._buffer + data).split(b"\n")
        return [line.decode("utf-8", "replace").rstrip("\r") for line in lines]

    def flush(self) -> list[str]:
        return self.push(b"\n") if self._buffer else []
