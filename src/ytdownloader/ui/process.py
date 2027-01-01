"""Runs yt-dlp in separate processes so the interface never blocks."""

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
from ..core.media import Collection, Media, parse_result
from ..core.options import NetworkOptions


def make_process(parent: QObject) -> QProcess:
    process = QProcess(parent)
    environment = QProcessEnvironment()
    for key, value in child_environment().items():
        environment.insert(key, value)
    process.setProcessEnvironment(environment)
    if sys.platform != "win32":
        # Dedicated group: stopping yt-dlp also stops the ffmpeg it launched.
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


def lookup_command(base: list[str], network: NetworkOptions, url: str, *options: str) -> list[str]:
    fixed = ["--dump-single-json", "--flat-playlist"]
    return [*base, *network.args(), *fixed, *options, "--", url]


def waiting_command(base: list[str], network: NetworkOptions) -> list[str]:
    """Looks up one video, whose link comes later through the standard input."""
    fixed = ["--dump-single-json", "--flat-playlist", "--no-playlist", "--batch-file", "-"]
    return [*base, *network.args(), *fixed]


class Lookup(QObject):
    """Fetches metadata; its raw answer lets a download skip that step.

    Starting yt-dlp takes about a second. Without a link, it starts anyway and waits for `open`.
    """

    finished = Signal()  # never emitted after cancel()

    def __init__(self, url: str, command: list[str], parent: QObject) -> None:
        super().__init__(parent)
        self.url = url
        self.running = True
        self.raw = b""
        self.result: Media | Collection | None = None
        self.error = ""
        self._process = make_process(self)
        self._process.finished.connect(self._on_finished)
        self._process.errorOccurred.connect(self._on_error)
        self.command = command
        self._process.start(command[0], command[1:])

    def open(self, url: str) -> None:
        self.url = url
        self._process.write(f"{url}\n".encode())
        self._process.closeWriteChannel()

    def cancel(self) -> None:
        self.running = False
        kill_tree(self._process)
        self._process.waitForFinished(3000)

    def _on_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart and self.running:
            self._finish(error=self._process.errorString())

    def _on_finished(self) -> None:
        if not self.running:
            return
        self.raw = bytes(self._process.readAllStandardOutput())
        errors = bytes(self._process.readAllStandardError()).decode("utf-8", "replace")
        try:
            data = json.loads(self.raw)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            lines = [x for x in errors.splitlines() if x.startswith("ERROR:")]
            self._finish(error=(lines or errors.splitlines() or ["No answer"])[-1])
            return
        try:
            self.result = parse_result(data)
        except ValueError as error:
            self._finish(error=str(error))
        else:
            self._finish()

    def _finish(self, error: str = "") -> None:
        self.running = False
        self.error = error.removeprefix("ERROR:").strip()
        self.finished.emit()


class LineReader:
    """Splits a byte stream into complete lines."""

    def __init__(self) -> None:
        self._buffer = b""
        self.log: deque[str] = deque(maxlen=300)

    def push(self, data: bytes) -> list[str]:
        # ffmpeg ends its progress lines with a bare carriage return.
        *lines, self._buffer = (self._buffer + data).replace(b"\r", b"\n").split(b"\n")
        return [line.decode("utf-8", "replace") for line in lines]

    def flush(self) -> list[str]:
        return self.push(b"\n") if self._buffer else []
