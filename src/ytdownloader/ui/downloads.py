"""Download queue: states, parallelism, cancellation and resuming."""

from __future__ import annotations

import contextlib
import shutil
import uuid
from collections.abc import Callable
from dataclasses import replace
from enum import Enum, auto
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, Signal

from ..core.errors import explain
from ..core.media import Media
from ..core.options import DownloadOptions, NetworkOptions, download_command
from ..core.progress import ProgressTracker
from .process import LineReader, Lookup, kill_tree, make_process

_TEMP_ROOT = ".ytdownloader-tmp"


class State(Enum):
    QUEUED = auto()
    RUNNING = auto()
    DONE = auto()
    FAILED = auto()
    CANCELLED = auto()


ACTIVE = (State.QUEUED, State.RUNNING)


class Job(QObject):
    changed = Signal()
    finished = Signal()

    def __init__(
        self,
        media: Media,
        options: DownloadOptions,
        destination: Path,
        parent: QObject | None = None,
        index: int | None = None,
        total: int = 0,
        lookup: Lookup | None = None,
    ) -> None:
        super().__init__(parent)
        self.media, self.options, self.destination = media, options, destination
        self.index, self.total = index, total
        self.state = State.QUEUED
        self.message = ""
        self.tracker = ProgressTracker()
        self._reader = LineReader()
        # Kept next to the destination, so finishing is a plain rename.
        self._temp_dir = destination / _TEMP_ROOT / uuid.uuid4().hex[:12]
        self._process: QProcess | None = None
        self._base_command: list[str] = []
        self._network = NetworkOptions()
        self._used_lookup = False
        self._lookup = lookup
        if lookup:
            lookup.setParent(self)

    @property
    def key(self) -> tuple:
        return self.media.url, self.options, self.destination

    @property
    def title(self) -> str:
        return self.tracker.title or self.media.title

    @property
    def log(self) -> str:
        return "\n".join(self._reader.log)

    def start(self, base_command: list[str], network: NetworkOptions) -> None:
        self._base_command, self._network = base_command, network
        self.message = ""
        try:
            self.destination.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            self._reader.log.append(str(error))
            self._finish(State.FAILED, explain(str(error)))
            return
        self.state = State.RUNNING
        if self._lookup and self._lookup.running:
            self._lookup.finished.connect(self._launch)
        else:
            self._launch()
        self.changed.emit()

    def _launch(self) -> None:
        self.tracker, self._reader = ProgressTracker(), LineReader()
        info_file = self._take_lookup()
        self._used_lookup = info_file is not None
        command = self._base_command + download_command(
            self.media.url,
            self.options,
            self._network,
            self.destination,
            self._temp_dir,
            self.index,
            self.total,
            info_file,
        )
        self._process = make_process(self)
        self._process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self._process.readyReadStandardOutput.connect(self._on_output)
        self._process.finished.connect(self._on_finished)
        self._process.errorOccurred.connect(self._on_error)
        self._process.start(command[0], command[1:])

    def _take_lookup(self) -> Path | None:
        """Consume the background lookup; None means yt-dlp has to do that work itself."""
        lookup, self._lookup = self._lookup, None
        if lookup is None:
            return None
        lookup.deleteLater()
        if not isinstance(lookup.result, Media):
            return None
        self.media = replace(self.media, title=lookup.result.title)
        path = self._temp_dir / "info.json"
        try:
            self._temp_dir.mkdir(parents=True, exist_ok=True)
            path.write_bytes(lookup.raw)
        except OSError:
            return None
        return path

    def cancel(self) -> None:
        """Stop the work but keep partial data so that it can be resumed."""
        if self.state not in ACTIVE:
            return
        if self._lookup:
            self._lookup.cancel()
            self._lookup.deleteLater()
            self._lookup = None
        if self._process:
            self.state = State.CANCELLED
            kill_tree(self._process)
        else:
            self._finish(State.CANCELLED)

    def requeue(self) -> None:
        self.state, self.message = State.QUEUED, ""
        self.changed.emit()

    def wait_stopped(self) -> None:
        if self._process:
            self._process.waitForFinished(3000)

    def discard_partial_files(self) -> None:
        shutil.rmtree(self._temp_dir, ignore_errors=True)
        with contextlib.suppress(OSError):  # still used by another download
            self._temp_dir.parent.rmdir()

    def _on_output(self) -> None:
        self._consume(self._reader.push(bytes(self._process.readAllStandardOutput())))
        if self.state is State.RUNNING:
            self.changed.emit()

    def _consume(self, lines: list[str]) -> None:
        for line in lines:
            if not self.tracker.feed(line) and line.strip():
                self._reader.log.append(line)

    def _on_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._reader.log.append(self._process.errorString())
            self._process.deleteLater()
            self._process = None
            self._finish(State.FAILED, "yt-dlp could not start. See the details.")

    def _on_finished(self) -> None:
        self._consume(self._reader.push(bytes(self._process.readAllStandardOutput())))
        self._consume(self._reader.flush())
        self._process.deleteLater()
        self._process = None
        path = self.tracker.filepath
        if self.state is State.CANCELLED:
            self._finish(State.CANCELLED)
        elif path and Path(path).is_file():
            self.discard_partial_files()
            # An error alongside a finished file only concerns an optional extra.
            self._finish(State.DONE, "Done, with a warning" if self.tracker.error else "")
        elif self._used_lookup:
            self._launch()  # the links found earlier may have expired: start from the URL
        else:
            self._finish(State.FAILED, explain(self.tracker.error))

    def _finish(self, state: State, message: str = "") -> None:
        self.state, self.message = state, message
        self.changed.emit()
        self.finished.emit()


class DownloadQueue(QObject):
    job_added = Signal(object)
    job_removed = Signal(object)
    changed = Signal()

    def __init__(
        self,
        command: Callable[[], list[str]],
        network: Callable[[], NetworkOptions],
        parallel: Callable[[], int],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._command, self._network, self._parallel = command, network, parallel
        self.jobs: list[Job] = []
        self._paused = False

    def add(self, *jobs: Job) -> int:
        """Add the jobs and return how many were accepted.

        An active duplicate is ignored: two processes would write the same file.
        """
        keys = {job.key for job in self.active()}
        added = 0
        for job in jobs:
            if job.key in keys:
                job.cancel()
                continue
            keys.add(job.key)
            job.setParent(self)
            job.finished.connect(self.pump)
            self.jobs.append(job)
            self.job_added.emit(job)
            added += 1
        self.pump()
        return added

    def retry(self, job: Job) -> None:
        if job.state not in ACTIVE:
            job.requeue()
            self.pump()

    def remove(self, job: Job) -> None:
        if job.state in ACTIVE:
            return
        job.discard_partial_files()
        self.jobs.remove(job)
        self.job_removed.emit(job)
        job.deleteLater()
        self.changed.emit()

    def clear_finished(self) -> None:
        for job in [j for j in self.jobs if j.state is State.DONE]:
            self.remove(job)

    def cancel_all(self) -> None:
        self._paused = True  # no queued job may start in the meantime
        for job in self.active():
            job.cancel()
        self._paused = False
        self.pump()

    def active(self) -> list[Job]:
        return [j for j in self.jobs if j.state in ACTIVE]

    def shutdown(self) -> None:
        self.cancel_all()
        for job in self.jobs:
            job.wait_stopped()
            job.discard_partial_files()

    def pump(self) -> None:
        """Start queued jobs within the chosen parallel limit."""
        if self._paused:
            return
        running = sum(j.state is State.RUNNING for j in self.jobs)
        for job in self.jobs:
            if running >= self._parallel():
                break
            if job.state is State.QUEUED:
                job.start(self._command(), self._network())
                running += job.state is State.RUNNING
        self.changed.emit()
