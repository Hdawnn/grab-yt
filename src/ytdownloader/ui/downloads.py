"""Download queue: states, parallelism, cancellation and resuming."""

from __future__ import annotations

import contextlib
import shutil
import time
import uuid
from collections.abc import Callable
from dataclasses import replace
from enum import Enum, auto
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, Signal

from ..core.errors import explain, may_be_outdated
from ..core.media import Collection, Media, is_youtube_link
from ..core.options import DownloadOptions, NetworkOptions, download_command, unique_path
from ..core.parts import can_split
from ..core.progress import ProgressTracker
from ..core.store import History, JobRecord
from .process import LineReader, Lookup, kill_tree, lookup_command, make_process

_TEMP_ROOT = ".ytdownloader-tmp"


class State(Enum):
    QUEUED = auto()
    RUNNING = auto()
    DONE = auto()
    FAILED = auto()
    CANCELLED = auto()


ACTIVE = (State.QUEUED, State.RUNNING)
_SAVED_STATES = {"pending": State.QUEUED, "cancelled": State.CANCELLED, "failed": State.FAILED}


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
        unchecked: bool = False,
        token: str = "",
    ) -> None:
        super().__init__(parent)
        self.media, self.options, self.destination = media, options, destination
        self.index, self.total = index, total
        self.state = State.QUEUED
        self.message = ""
        self.outdated = False  # failed in a way that a newer yt-dlp could fix
        self.on_hold = False  # queued, but not to be started yet
        self.repaired = False  # had its second chance
        self.tracker = ProgressTracker()
        self._reader = LineReader()
        # Kept next to the destination, so finishing is a plain rename.
        self._token = token or uuid.uuid4().hex[:12]
        self._work_dir = destination / _TEMP_ROOT / self._token
        self._unchecked = unchecked  # the link may turn out to be a list
        self._process: QProcess | None = None
        self._base_command: list[str] = []
        self._network = NetworkOptions()
        self._used_lookup = False
        self.split_refused = False  # the site only accepted a single connection
        self._lookup = lookup
        if lookup:
            lookup.setParent(self)

    @classmethod
    def from_record(cls, record: JobRecord) -> Job:
        job = cls(
            Media(record.url, record.title, record.author, record.duration, record.thumbnail),
            record.options,
            record.destination,
            index=record.index,
            total=record.total,
            unchecked=record.unchecked,
            token=record.token,
        )
        job.state = _SAVED_STATES[record.state]
        job.message = "" if job.state is State.QUEUED else record.message
        job.tracker.fraction = record.fraction
        return job

    def record(self) -> JobRecord:
        return JobRecord(
            url=self.media.url,
            title=self.title,
            options=self.options,
            destination=self.destination,
            token=self._token,
            state={State.CANCELLED: "cancelled", State.FAILED: "failed"}.get(self.state, "pending"),
            message=self.message,
            fraction=self.tracker.fraction,
            index=self.index,
            total=self.total,
            unchecked=self._unchecked,
            author=self.media.author,
            duration=self.media.duration,
            thumbnail=self.media.thumbnail,
        )

    @property
    def key(self) -> tuple[str, DownloadOptions, Path]:
        return self.media.url, self.options, self.destination

    @property
    def title(self) -> str:
        return self.tracker.title or self.media.title

    @property
    def log(self) -> str:
        return "\n".join(self._reader.log)

    def start(self, base_command: list[str], network: NetworkOptions) -> None:
        self._base_command, self._network = base_command, network
        self._check_parts()
        self.message = ""
        try:
            self.destination.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            self._reader.log.append(str(error))
            self._fail(str(error))
            return
        self.state = State.RUNNING
        if self._unchecked and not self._lookup:
            url = self.media.url
            command = lookup_command(base_command, network, url, "--no-playlist")
            self._lookup = Lookup(url, command, self)
        if self._lookup and self._lookup.running:
            self._lookup.finished.connect(self._on_looked_up)
        else:
            self._launch()
        self.changed.emit()

    def name(self, details: Media) -> None:
        """Show a title until yt-dlp gives the full details."""
        if self.media.title == self.media.url:
            self.media = replace(self.media, title=details.title, author=details.author)
            self.changed.emit()

    def complete(self, path: Path) -> None:
        """Finish at once with a file from an earlier download."""
        self.tracker.filepath, self.tracker.fraction = str(path), 1.0
        self._finish(State.DONE, "Already downloaded")

    def _on_looked_up(self) -> None:
        result = self._lookup.result
        if self._unchecked and not isinstance(result, Media):
            error, self._lookup = self._lookup.error, None
            if isinstance(result, Collection):
                error = "This link is a list. Paste it on its own to pick from it."
            self._reader.log.append(error)
            self._fail(error)
            return
        self._launch()

    def _launch(self) -> None:
        self.tracker, self._reader = ProgressTracker(), LineReader()
        info_file = self._take_lookup()
        self._used_lookup = info_file is not None
        command = self._base_command + download_command(
            self.media.url,
            self.options,
            self._network,
            self._work_dir,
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
        self.media = replace(lookup.result, url=self.media.url)
        self._unchecked = False
        path = self._work_dir / "info.json"
        try:
            self._work_dir.mkdir(parents=True, exist_ok=True)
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
            self.on_hold = False
            self._finish(State.CANCELLED)

    def requeue(self) -> None:
        self.state, self.message, self.on_hold = State.QUEUED, "", False
        self.changed.emit()

    def hold(self) -> None:
        """Wait for the tools to be updated before a second try."""
        self.state, self.message = State.QUEUED, "Updating the tools, then trying again"
        self.on_hold = self.repaired = True
        self.changed.emit()

    def wait_stopped(self) -> None:
        """A cancelled process may need a moment to disappear and release its files."""
        if self._process:
            self._process.waitForFinished(3000)

    def discard_partial_files(self) -> None:
        shutil.rmtree(self._work_dir, ignore_errors=True)
        with contextlib.suppress(OSError):  # still used by another download
            self._work_dir.parent.rmdir()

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
            self._deliver(Path(path))
        elif self._used_lookup and not self.tracker.clip_out_of_range:
            # The links found earlier may have expired: start from the URL.
            self._check_parts()
            self._launch()
        elif self._network.connections > 1 and self.tracker.refusal:
            self._network = replace(self._network, split=False)
            self.split_refused = True
            self._launch()
        else:
            self._fail(self.tracker.error or self.tracker.refusal)

    def _check_parts(self) -> None:
        if is_youtube_link(self.media.url) and not can_split(self._work_dir / "parts"):
            self._network = replace(self._network, split=False)

    def _deliver(self, source: Path) -> None:
        """Move the finished file to its destination, without replacing another one."""
        try:
            target = _move(source, unique_path(self.destination, source.name))
        except OSError as error:
            self._reader.log.append(str(error))
            self._fail(str(error))
            return
        self.tracker.filepath = str(target)
        self.discard_partial_files()
        # An error alongside a finished file only concerns an optional extra.
        self._finish(State.DONE, "Done, with a warning" if self.tracker.error else "")

    def _fail(self, error: str) -> None:
        self.outdated = may_be_outdated(error)
        self._finish(State.FAILED, explain(error))

    def _finish(self, state: State, message: str = "") -> None:
        self.state, self.message = state, message
        self.changed.emit()
        self.finished.emit()


def _move(source: Path, target: Path) -> Path:
    for _ in range(5):
        try:
            return source.rename(target)
        except PermissionError:
            time.sleep(0.1)  # Windows: an antivirus may still be reading the new file
    return source.rename(target)


class DownloadQueue(QObject):
    """Holds the jobs; nothing starts before `resume`."""

    job_added = Signal(object)
    job_removed = Signal(object)
    changed = Signal()
    idle = Signal(list)  # the jobs that ended since the queue was last idle
    tools_suspected = Signal()  # some jobs wait for newer tools, until `release_held`

    def __init__(
        self,
        command: Callable[[], list[str]],
        network: Callable[[], NetworkOptions],
        parallel: Callable[[], int],
        history: History,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._command, self._network, self._parallel = command, network, parallel
        self._history = history
        self.jobs: list[Job] = []
        self._ended: list[Job] = []
        self._split = True  # until a site refuses it
        self._paused = True
        self._pumping = False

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
            self._register(job)
            added += 1
        self.pump()
        return added

    def restore(self, jobs: list[Job]) -> None:
        """Bring back the jobs of the previous session, in their previous state."""
        for job in jobs:
            self._register(job)
        self.pump()

    def _register(self, job: Job) -> None:
        job.setParent(self)
        job.finished.connect(lambda: self._on_finished(job))
        self.jobs.append(job)
        self.job_added.emit(job)

    def resume(self) -> None:
        self._paused = False
        self.pump()

    def _on_finished(self, job: Job) -> None:
        if job.state is State.FAILED and job.outdated and not job.repaired:
            job.hold()
            self.tools_suspected.emit()
        if job.state is State.DONE:
            self._split = self._split and not job.split_refused
            # Losing an entry only means that a file could be downloaded again.
            with contextlib.suppress(OSError):
                self._history.add(job.key, Path(job.tracker.filepath))
        if job.state in (State.DONE, State.FAILED):
            self._ended.append(job)
        self.pump()

    def release_held(self) -> None:
        for job in self.jobs:
            if job.on_hold:
                job.requeue()
        self.pump()

    def retry(self, job: Job) -> None:
        if job.state not in ACTIVE:
            job.wait_stopped()
            job.repaired = False
            job.requeue()
            self.pump()

    def remove(self, job: Job) -> None:
        if job.state in ACTIVE:
            return
        job.wait_stopped()
        job.discard_partial_files()
        self.jobs.remove(job)
        self.job_removed.emit(job)
        job.deleteLater()
        self.changed.emit()

    def clear_finished(self) -> None:
        for job in [j for j in self.jobs if j.state is State.DONE]:
            self.remove(job)

    def cancel_all(self) -> None:
        paused, self._paused = self._paused, True  # no queued job may start in the meantime
        for job in self.active():
            job.cancel()
        self._paused = paused
        self.pump()

    def active(self) -> list[Job]:
        return [j for j in self.jobs if j.state in ACTIVE]

    def records(self) -> list[JobRecord]:
        return [j.record() for j in self.jobs if j.state is not State.DONE]

    def shutdown(self) -> None:
        """Stop everything but keep the partial files for the next session."""
        self._paused = True
        for job in self.active():
            job.cancel()
        for job in self.jobs:
            job.wait_stopped()

    def pump(self) -> None:
        """Start queued jobs within the chosen parallel limit."""
        if self._pumping:  # a job ended right away: the loop below goes on with the next one
            return
        if not self._paused:
            self._pumping = True
            try:
                self._start_queued()
            finally:
                self._pumping = False
        self.changed.emit()
        if self._ended and not self._paused and not self.active():
            ended, self._ended = self._ended, []
            self.idle.emit(ended)

    def _start_queued(self) -> None:
        running = sum(j.state is State.RUNNING for j in self.jobs)
        for job in self.jobs:
            if running >= self._parallel():
                break
            if job.state is not State.QUEUED or job.on_hold:
                continue
            if saved := self._history.find(job.key):
                job.discard_partial_files()
                job.complete(saved)
            else:
                network = self._network()
                job.start(self._command(), replace(network, split=network.split and self._split))
                running += job.state is State.RUNNING
