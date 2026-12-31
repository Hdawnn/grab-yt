"""Main window: ties together the input, the options and the queue."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QTimer
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME
from ..core.engine import Engine
from ..core.errors import explain
from ..core.media import (
    CHANNEL_PREVIEW,
    Collection,
    Media,
    Query,
    format_duration,
    parse_query,
)
from ..core.options import NetworkOptions, safe_folder_name
from ..core.settings import Settings
from .background import EngineInstaller
from .downloads import DownloadQueue, Job, State
from .process import Lookup
from .settings_dialog import SettingsDialog
from .widgets import CollectionView, ElidedLabel, JobRow, OptionsPanel, label


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings, settings_path: Path, engine: Engine) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(860, 720)
        self.setMinimumSize(700, 520)
        self.setAcceptDrops(True)
        self.settings, self._settings_path, self.engine = settings, settings_path, engine
        if not settings.destination:
            settings.destination = _default_destination()
        self._prefetch: Lookup | None = None  # a video, looked up as soon as its link appears
        self._listing: Lookup | None = None  # a playlist, channel or search the user asked for
        self._listing_query = Query("")
        self._collection: Collection | None = None
        self._rows: dict[Job, JobRow] = {}

        self.queue = DownloadQueue(
            command=lambda: self.engine.paths().base_command(),
            network=self._network,
            parallel=lambda: self.settings.parallel_downloads,
            parent=self,
        )
        self.queue.job_added.connect(self._add_row)
        self.queue.job_removed.connect(self._remove_row)
        self.queue.changed.connect(self._refresh_queue)
        self.installer = EngineInstaller(self)
        self.installer.progress.connect(self._on_engine_progress)
        self.installer.finished.connect(self._on_engine_ready)
        self.installer.failed.connect(self._on_engine_failed)
        self._typing = QTimer(self)
        self._typing.setSingleShot(True)
        self._typing.setInterval(150)
        self._typing.timeout.connect(self._start_prefetch)

        self._build()
        self._prepare_engine()

    # --- Layout -----------------------------------------------------------------------------

    def _build(self) -> None:
        self.url = QLineEdit()
        self.url.setObjectName("url")
        self.url.setPlaceholderText("Paste a link, or type words to search YouTube")
        self.url.setAccessibleName("Link or search")
        self.url.setClearButtonEnabled(True)
        self.url.returnPressed.connect(self.submit)
        self.url.textChanged.connect(self._typing.start)
        paste = QPushButton("Paste")
        paste.clicked.connect(lambda: self._receive(QGuiApplication.clipboard().text()))
        self.download_button = QPushButton("Download")
        self.download_button.setObjectName("primary")
        self.download_button.clicked.connect(self.submit)
        settings = QPushButton("Settings")
        settings.clicked.connect(self._open_settings)
        top = QHBoxLayout()
        top.addWidget(self.url, 1)
        for button in (paste, self.download_button, settings):
            top.addWidget(button)

        self.notice = label(name="muted")
        self.notice.setWordWrap(True)
        self.notice_bar = QProgressBar()
        self.notice_bar.setTextVisible(False)
        self.notice_button = QPushButton()
        self.notice_button.clicked.connect(self._run_notice_action)
        self._notice_action: Callable[[], None] | None = None
        notice_row = QHBoxLayout()
        notice_row.addWidget(self.notice, 1)
        notice_row.addWidget(self.notice_bar, 1)
        notice_row.addWidget(self.notice_button)

        self.options = OptionsPanel(self.settings)
        self.destination = ElidedLabel(self.settings.destination, "muted")
        change = QPushButton("Change…")
        change.clicked.connect(self._choose_destination)
        folder = QHBoxLayout()
        folder.addWidget(label("Save to"))
        folder.addWidget(self.destination, 1)
        folder.addWidget(change)

        self.collection = CollectionView()
        self.collection.download_requested.connect(self._download_selection)
        self.collection.load_all_requested.connect(self._load_whole_channel)
        self.collection.closed.connect(self._close_collection)
        self.collection.hide()

        self.queue_title = label("Downloads", "heading")
        self.cancel_all = QPushButton("Cancel all")
        self.cancel_all.clicked.connect(lambda: self._in_bulk(self.queue.cancel_all))
        self.clear = QPushButton("Clear completed")
        self.clear.clicked.connect(lambda: self._in_bulk(self.queue.clear_finished))
        queue_header = QHBoxLayout()
        queue_header.addWidget(self.queue_title, 1)
        queue_header.addWidget(self.cancel_all)
        queue_header.addWidget(self.clear)
        self._rows_view = QWidget()
        self._rows_view.setObjectName("plain")
        self._rows_layout = QVBoxLayout(self._rows_view)
        self._rows_layout.setContentsMargins(0, 0, 6, 0)
        self.empty = label("Videos, playlists, channels, Shorts and YouTube Music links.", "muted")
        self._rows_layout.addWidget(self.empty)
        self._rows_layout.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self._rows_view)

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(18, 18, 18, 14)
        layout.setSpacing(12)
        layout.addLayout(top)
        layout.addLayout(notice_row)
        layout.addWidget(self.options)
        layout.addLayout(folder)
        layout.addWidget(self.collection, 3)
        layout.addLayout(queue_header)
        layout.addWidget(scroll, 2)
        self.setCentralWidget(central)
        QShortcut(QKeySequence("Ctrl+L"), self, self.url.setFocus)
        self._set_notice("")
        self._refresh_queue()

    # --- External tools ---------------------------------------------------------------------

    def _prepare_engine(self) -> None:
        missing = self.engine.missing()
        self.download_button.setEnabled(not missing)
        if missing:
            self._set_notice("Installing the tools for the first time (about 150 MB)…", busy=True)
            self.installer.start(self.engine, missing)
        elif self.engine.update_due():
            self.installer.start(self.engine, ["yt-dlp"])  # quiet: the app stays usable

    def _on_engine_progress(self, name: str, fraction: float) -> None:
        self._set_notice(f"Downloading {name}…", busy=True)
        self.notice_bar.setRange(0, 1000 if fraction >= 0 else 0)
        self.notice_bar.setValue(round(max(fraction, 0) * 1000))

    def _on_engine_ready(self, changed: list[str]) -> None:
        if changed:
            self._set_notice(f"Tools up to date: {', '.join(changed)}.")
        elif not self._listing:
            self._set_notice("")
        self.download_button.setEnabled(not self.engine.missing())
        self._start_prefetch()

    def _on_engine_failed(self, message: str) -> None:
        if self.engine.missing():
            self._set_notice(message, action=("Try again", self._prepare_engine))
        else:  # the installed version keeps working
            self._set_notice(f"Update postponed. {message}")

    def _update_engine(self) -> None:
        names = sorted({*self.engine.installed(), *self.engine.missing()})
        self._set_notice("Checking for updates…", busy=True)
        self.installer.start(self.engine, names)

    # --- Lookups ----------------------------------------------------------------------------

    def _lookup(self, query: Query, *options: str) -> Lookup:
        command = [*self.engine.paths().base_command(), *self._network().args()]
        command += ["--dump-single-json", "--flat-playlist", *options, "--", query.url]
        return Lookup(query.url, command, self)

    def _start_prefetch(self) -> None:
        """Look the video up while the user is still choosing a format."""
        self._typing.stop()
        try:
            query = parse_query(self.url.text())
        except ValueError:
            query = Query("")
        if self._prefetch and self._prefetch.url == query.url:
            return
        self._drop_prefetch()
        if query.is_video and not self.engine.missing():
            self._prefetch = self._lookup(query, "--no-playlist")
            self._prefetch.finished.connect(self._on_prefetched)

    def _on_prefetched(self) -> None:
        # A failure stays silent: the download will try again and report it.
        if self._prefetch and isinstance(self._prefetch.result, Media) and not self._listing:
            media = self._prefetch.result
            parts = (f"Ready: {media.title}", media.author, format_duration(media.duration))
            self._set_notice("  ·  ".join(p for p in parts if p))

    def _drop_prefetch(self) -> None:
        if self._prefetch:
            self._prefetch.cancel()
            self._prefetch.deleteLater()
            self._prefetch = None

    def _list(self, query: Query, whole: bool = False) -> None:
        self._stop_listing()
        self._listing_query = query
        limited = query.is_channel and not whole
        options = ["--yes-playlist", *(["-I", f"1:{CHANNEL_PREVIEW}"] if limited else [])]
        if not (query.playlist_url or query.is_channel):
            options = ["--no-playlist"]
        self._listing = self._lookup(query, *options)
        self._listing.finished.connect(self._on_listed)
        self._set_notice("Loading the list…", busy=True, action=("Stop", self._stop_listing))

    def _stop_listing(self) -> None:
        if self._listing:
            self._listing.cancel()
            self._listing.deleteLater()
            self._listing = None
        self._set_notice("")

    def _on_listed(self) -> None:
        lookup, self._listing = self._listing, None
        self._set_notice("")
        if isinstance(lookup.result, Collection):
            self._collection = lookup.result
            count = len(lookup.result.entries)
            partial = self._listing_query.is_channel and count == CHANNEL_PREVIEW
            self.collection.show_collection(lookup.result, partial)
            self.collection.show()
        elif isinstance(lookup.result, Media):  # another site, where only yt-dlp could tell
            self._download_video(lookup.url, lookup)
            return
        else:
            self._set_notice(explain(lookup.error))
            self.notice.setToolTip(lookup.error)
        lookup.deleteLater()

    def _load_whole_channel(self) -> None:
        self._list(self._listing_query, whole=True)

    # --- Downloads --------------------------------------------------------------------------

    def submit(self) -> None:
        if self.engine.missing():
            return
        try:
            query = parse_query(self.url.text())
        except ValueError as error:
            self._set_notice(str(error))
            return
        if not query.is_video:
            self._list(query)
            return
        lookup = None
        if self._prefetch and self._prefetch.url == query.url:
            lookup, self._prefetch = self._prefetch, None
        self._download_video(query.url, lookup)
        if query.playlist_url:
            playlist = Query(query.playlist_url, playlist_url=query.playlist_url)
            self._set_notice(
                "This video belongs to a playlist.",
                action=("Load the playlist", lambda: self._list(playlist)),
            )

    def _download_video(self, url: str, lookup: Lookup | None) -> None:
        if lookup:
            lookup.finished.disconnect()
        title = lookup.result.title if lookup and isinstance(lookup.result, Media) else url
        options, folder = self.options.options(), Path(self.settings.destination)
        self._save_settings()
        self.url.clear()
        self._set_notice("")
        self._enqueue([Job(Media(url, title), options, folder, lookup=lookup)])

    def _download_selection(self) -> None:
        collection, options = self._collection, self.options.options()
        folder, numbering = Path(self.settings.destination), {}
        if not collection.is_search:
            folder /= safe_folder_name(collection.title)
            numbering = {"total": len(collection.entries)}
        jobs = [
            Job(media, options, folder, index=position if numbering else None, **numbering)
            for position, media in self.collection.selected()
        ]
        self._save_settings()
        self._close_collection()
        self.url.clear()
        self._enqueue(jobs)

    def _enqueue(self, jobs: list[Job]) -> None:
        added = self._in_bulk(lambda: self.queue.add(*jobs))
        if added < len(jobs):
            self._set_notice("Items already in the queue were skipped.")

    def _close_collection(self) -> None:
        self.collection.hide()
        self._collection = None

    def _in_bulk(self, action: Callable[[], int | None]) -> int | None:
        """Hide the queue during the action: one layout pass instead of one per row."""
        self._rows_view.hide()
        try:
            return action()
        finally:
            self._rows_view.show()

    def _add_row(self, job: Job) -> None:
        row = JobRow(job)
        row.cancel_requested.connect(lambda j: j.cancel())
        row.retry_requested.connect(self.queue.retry)
        row.remove_requested.connect(self.queue.remove)
        self._rows[job] = row
        self._rows_layout.insertWidget(self._rows_layout.count() - 1, row)

    def _remove_row(self, job: Job) -> None:
        row = self._rows.pop(job)
        self._rows_layout.removeWidget(row)
        row.deleteLater()

    # --- Interface state --------------------------------------------------------------------

    def _set_notice(
        self,
        text: str,
        busy: bool = False,
        action: tuple[str, Callable[[], None]] | None = None,
    ) -> None:
        self.notice.setText(text)
        self.notice.setToolTip("")
        self.notice.setVisible(bool(text))
        self.notice_bar.setRange(0, 0)
        self.notice_bar.setVisible(busy)
        self._notice_action = action[1] if action else None
        self.notice_button.setText(action[0] if action else "")
        self.notice_button.setVisible(action is not None)

    def _run_notice_action(self) -> None:
        if self._notice_action:
            self._notice_action()

    def _refresh_queue(self) -> None:
        jobs = self.queue.jobs
        done = sum(j.state is State.DONE for j in jobs)
        suffix = f"  ·  {done}/{len(jobs)} completed" if jobs else ""
        self.queue_title.setText(f"Downloads{suffix}")
        self.empty.setVisible(not jobs)
        self.cancel_all.setVisible(bool(self.queue.active()))
        self.clear.setVisible(done > 0)

    # --- Actions ----------------------------------------------------------------------------

    def _receive(self, text: str) -> None:
        """A pasted or dropped link: start working on it right away."""
        self.url.setText(text.strip())
        self._start_prefetch()

    def _choose_destination(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Save to", self.settings.destination)
        if path:
            self.settings.destination = str(Path(path))
            self.destination.set_text(self.settings.destination)
            self._save_settings()

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self.settings, self)
        dialog.accepted.connect(self._apply_settings)
        dialog.update_requested.connect(self._update_engine)
        dialog.exec()

    def _apply_settings(self) -> None:
        if not self.installer.busy:
            self.engine = Engine(self.engine.root, self.settings.nightly_engine)
        self._save_settings()
        self._drop_prefetch()  # it used the previous cookies
        self._start_prefetch()
        self.queue.pump()

    def _network(self) -> NetworkOptions:
        return NetworkOptions(
            self.settings.rate_limit_kib, self.settings.cookies_browser, self.settings.cookies_file
        )

    def _save_settings(self) -> None:
        self.options.store()
        try:
            self.settings.save(self._settings_path)
        except OSError as error:
            self._set_notice(f"Settings were not saved: {error}")

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls() or event.mimeData().hasText():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        data = event.mimeData()
        event.acceptProposedAction()
        self._receive(data.urls()[0].toString() if data.hasUrls() else data.text())

    def closeEvent(self, event) -> None:
        if active := len(self.queue.active()):
            answer = QMessageBox.question(
                self,
                "Quit?",
                f"{active} unfinished download(s) will be abandoned and their partial files "
                "deleted.",
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self._typing.stop()
        self._drop_prefetch()
        self._stop_listing()
        self.queue.shutdown()
        self._save_settings()
        event.accept()


def _default_destination() -> str:
    location = QStandardPaths.StandardLocation.DownloadLocation
    return QStandardPaths.writableLocation(location) or str(Path.home())
