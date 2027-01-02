"""Main window: ties together the input, the options and the queue."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QDir, QEvent, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QGuiApplication,
    QKeySequence,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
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
from ..core.errors import explain, may_be_outdated
from ..core.media import (
    CHANNEL_PREVIEW,
    Collection,
    Media,
    Query,
    inserted_link,
    is_youtube_link,
    parse_queries,
)
from ..core.options import DownloadOptions, NetworkOptions, safe_folder_name
from ..core.settings import Settings
from ..core.store import History, load_queue, save_queue
from ..core.updates import RELEASES, install_update, updatable_file
from .background import EngineInstaller, QuickDetails
from .downloads import DownloadQueue, Job, State
from .motion import WheelGlide
from .notifier import Notifier, summary
from .process import Lookup, lookup_command, waiting_command
from .settings_dialog import SettingsDialog
from .theme import SCROLL_BAR, apply_theme, paint_title_bar
from .thumbnails import Logo, ThumbnailLoader
from .updater import Updater
from .widgets import (
    Button,
    CollectionView,
    ElidedLabel,
    JobRow,
    OptionsPanel,
    PreviewPanel,
    label,
    text_button,
)

_ROOM_FOR_BOTH = 700  # height needed to show a list above the queue
_TOOLS_ARE_FRESH = 600  # seconds during which checking the tools again is pointless
_MARGIN = 24  # on the left and right of the window
_COLUMNS_GAP = 28  # between the picture and the options
_UPDATE_CHECK = 24 * 3600 * 1000  # milliseconds


_LOADING = "Loading the details…"


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings, settings_path: Path, engine: Engine) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(820, 560)
        screen = self.screen().availableSize()
        self.resize(min(940, screen.width()), min(800, screen.height() - 40))
        self.setAcceptDrops(True)
        self.settings, self._settings_path, self.engine = settings, settings_path, engine
        if not settings.destination:
            settings.destination = _default_destination()
        self._prefetch: Lookup | None = None  # a video, looked up as soon as its link appears
        self._quick: Media | None = None  # title and channel, known before the rest
        self._followed: Job | None = None  # stays in the preview once its download is asked for
        self._spare: Lookup | None = None  # started in advance, waiting for a link
        self._listing: Lookup | None = None  # a playlist, channel or search the user asked for
        self._listing_query = Query("")
        self._list_again: Callable[[], None] | None = None  # once the tools are updated
        self._collection: Collection | None = None
        self._rows: dict[Job, JobRow] = {}
        self._offered_links: set[str] = set()  # copied links are picked up only once
        self._picked_link = ""
        self._updating = False
        self.thumbnails = ThumbnailLoader(self)

        self.queue = DownloadQueue(
            command=lambda: self.engine.paths().base_command(),
            network=self._network,
            parallel=lambda: self.settings.parallel_downloads,
            history=History(settings_path.with_name("history.json")),
            parent=self,
        )
        self.queue.job_added.connect(self._add_row)
        self.queue.job_removed.connect(self._remove_row)
        self.queue.changed.connect(self._refresh_queue)
        self.queue.idle.connect(self._on_idle)
        self.queue.tools_suspected.connect(self._repair_tools)
        self._queue_path = settings_path.with_name("queue.json")
        self._saving = QTimer(self)  # groups the many changes of a bulk action
        self._saving.setSingleShot(True)
        self._saving.setInterval(500)
        self._saving.timeout.connect(self._save_queue)
        self.notifier = Notifier(self)
        self.notifier.clicked.connect(self._bring_to_front)
        self.quick_details = QuickDetails(self)
        self.quick_details.found.connect(self._on_quick_details)
        self.installer = EngineInstaller(self)
        self.installer.progress.connect(self._on_engine_progress)
        self.installer.finished.connect(self._on_engine_ready)
        self.installer.failed.connect(self._on_engine_failed)
        self.updater = Updater(updatable_file(), engine.root.with_name("updates"), self)
        self.updater.available.connect(self._offer_update)
        self.updater.progress.connect(self._on_update_progress)
        self.updater.ready.connect(self._on_update_ready)
        self.updater.failed.connect(self._on_update_failed)
        daily = QTimer(self)
        daily.timeout.connect(self.updater.check)
        daily.start(_UPDATE_CHECK)
        self._typing = QTimer(self)
        self._typing.setSingleShot(True)
        self._typing.setInterval(150)
        self._typing.timeout.connect(self._start_prefetch)

        apply_theme(self, settings.color)
        self._build()
        self._restore_queue()
        self._prepare_engine()
        self.updater.check()
        QGuiApplication.clipboard().dataChanged.connect(self._pick_up_link)

    # --- Layout -----------------------------------------------------------------------------

    def _build(self) -> None:
        self.url = QLineEdit()
        self.url.setObjectName("url")
        self.url.setPlaceholderText("Paste a link, or type words to search YouTube")
        self.url.setAccessibleName("Link or search")
        self.url.setClearButtonEnabled(True)
        self.url.returnPressed.connect(self.submit)
        self.url.textChanged.connect(self._typing.start)
        self.url.textEdited.connect(self._on_edited)
        paste = text_button("Paste")
        paste.clicked.connect(lambda: self._receive(QGuiApplication.clipboard().text()))
        self.download_button = Button("Download", "primary")
        self.download_button.clicked.connect(self.submit)
        settings = text_button("Settings")
        settings.clicked.connect(self._open_settings)
        self.update_button = text_button("")
        self.update_button.clicked.connect(self._update_app)
        self.update_button.hide()
        top = QHBoxLayout()
        top.setSpacing(0)
        top.addWidget(Logo(28))
        top.addSpacing(16)
        top.addWidget(self.url, 1)
        top.addWidget(paste)
        top.addSpacing(18)
        for button in (self.download_button, settings, self.update_button):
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

        self.preview = PreviewPanel(self.thumbnails, self)
        self.options = OptionsPanel(self.settings)
        self.destination = ElidedLabel(_shown(self.settings.destination), "muted")
        change = text_button("Change…")
        change.clicked.connect(self._choose_destination)
        folder = QHBoxLayout()
        folder.addWidget(label("Save to"))
        folder.addWidget(self.destination, 1)
        folder.addWidget(change)
        choices = QVBoxLayout()
        choices.setSpacing(12)
        choices.addWidget(self.options)
        choices.addStretch()
        choices.addLayout(folder)
        columns = QHBoxLayout()
        columns.setSpacing(_COLUMNS_GAP)
        columns.addWidget(self.preview)
        columns.addLayout(choices, 1)

        self.collection = CollectionView(self.thumbnails)
        self.collection.download_requested.connect(self._download_selection)
        self.collection.load_all_requested.connect(self._load_whole_channel)
        self.collection.closed.connect(self._close_collection)
        self.collection.hide()

        self.queue_count = label(name="muted")
        self.cancel_all = text_button("Cancel all", "quiet")
        self.cancel_all.clicked.connect(lambda: self._in_bulk(self.queue.cancel_all))
        self.clear = text_button("Clear completed", "quiet")
        self.clear.clicked.connect(lambda: self._in_bulk(self.queue.clear_finished))
        queue_header = QHBoxLayout()
        queue_header.setSpacing(12)
        queue_header.addWidget(label("Downloads", "section"))
        queue_header.addWidget(self.queue_count, 1)
        queue_header.addWidget(self.cancel_all)
        queue_header.addWidget(self.clear)
        self._rows_view = QWidget()
        self._rows_view.setObjectName("plain")
        self._rows_layout = QVBoxLayout(self._rows_view)
        self._rows_layout.setSpacing(0)
        self.empty = label("Videos, playlists, channels, Shorts and YouTube Music links.", "muted")
        self._rows_layout.addWidget(self.empty)
        self._rows_layout.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self._rows_view)
        WheelGlide(scroll)
        # The scroll bar takes its place in the margin, so that the rows never move.
        bar = scroll.verticalScrollBar()
        bar.rangeChanged.connect(lambda _low, high: self._leave_room(SCROLL_BAR if high else 0))
        self._leave_room(0)
        self.queue_section = QWidget()
        section = QVBoxLayout(self.queue_section)
        section.setContentsMargins(0, 0, 0, 0)
        section.setSpacing(8)
        section.addLayout(queue_header)
        section.addWidget(scroll, 1)

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(_MARGIN, 20, 0, 0)
        layout.setSpacing(18)
        for row in (top, notice_row, columns, queue_header, self.collection.layout()):
            row.setContentsMargins(0, 0, _MARGIN, 0)
        layout.addLayout(top)
        layout.addLayout(notice_row)
        layout.addLayout(columns)
        layout.addWidget(self.collection, 5)
        layout.addWidget(self.queue_section, 2)
        self.setCentralWidget(central)
        QShortcut(QKeySequence("Ctrl+L"), self, self.url.setFocus)
        self._set_notice("")
        self._refresh_queue()

    # --- Previous session -------------------------------------------------------------------

    def _restore_queue(self) -> None:
        jobs = [Job.from_record(record) for record in load_queue(self._queue_path)]
        if jobs:
            self._in_bulk(lambda: self.queue.restore(jobs))
        self.queue.changed.connect(self._saving.start)

    def _save_queue(self) -> None:
        self._saving.stop()
        try:
            save_queue(self._queue_path, self.queue.records())
        except OSError as error:
            self._set_notice(f"The queue was not saved: {error}")

    # --- External tools ---------------------------------------------------------------------

    def _prepare_engine(self) -> None:
        missing = self.engine.missing()
        self.download_button.setEnabled(not missing)
        if missing:
            self._set_notice("Installing the tools for the first time (about 150 MB)…", busy=True)
            self.installer.start(self.engine, missing)
            return
        self.queue.resume()
        self._prepare_spare()
        if self.engine.update_due():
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
        ready = not self.engine.missing()
        self.download_button.setEnabled(ready)
        if ready:
            self.queue.resume()
        self._start_prefetch()
        self._prepare_spare()
        self._try_again()

    def _on_engine_failed(self, message: str) -> None:
        if self.engine.missing():
            self._set_notice(message, action=("Try again", self._prepare_engine))
        else:  # the installed version keeps working
            self._set_notice(f"Update postponed. {message}")
            self._try_again()

    def _repair_tools(self) -> None:
        """A site changed something: get the latest yt-dlp, then try once more."""
        if self.installer.busy:
            return  # what waits is released when it ends
        if self.engine.checked_within(_TOOLS_ARE_FRESH):
            self._try_again()
        else:
            self.installer.start(self.engine, ["yt-dlp"])

    def _try_again(self) -> None:
        self.queue.release_held()
        again, self._list_again = self._list_again, None
        if again:
            again()

    def _update_engine(self) -> None:
        names = sorted({*self.engine.installed(), *self.engine.missing()})
        self._set_notice("Checking for updates…", busy=True)
        self.installer.start(self.engine, names)

    # --- Lookups ----------------------------------------------------------------------------

    def _lookup(self, query: Query, *options: str) -> Lookup:
        base = self.engine.paths().base_command()
        return Lookup(query.url, lookup_command(base, self._network(), query.url, *options), self)

    def _start_prefetch(self) -> None:
        """Look the video up while the user is still choosing a format."""
        self._typing.stop()
        try:
            queries = parse_queries(self.url.text())
        except ValueError:
            queries = [Query("")]
        if len(queries) > 1:
            self._drop_prefetch()
            self._set_notice(f"{len(queries)} links ready to download.")
            self._notice_about_input = True
            self.preview.show_link(
                Media(queries[0].url, f"{len(queries)} links"), "Press Download to add them all"
            )
            self.options.set_media(None)
            return
        query = queries[0]
        if self._prefetch and self._prefetch.url == query.url:
            return
        self._drop_prefetch()
        if self._notice_about_input:
            self._set_notice("")
        if self.url.text().strip():
            self._followed = None
        self._show_followed()
        self.options.set_media(None)
        if query.is_video and not self.engine.missing():
            self._prefetch = self._take_spare()
            self._prefetch.open(query.url)
            self._prefetch.finished.connect(self._on_prefetched)
            self.quick_details.fetch(query.url)
            self.preview.show_link(Media(query.url, _LOADING), "Ready to download")

    def _on_quick_details(self, details: Media) -> None:
        self._quick = details
        for job in self.queue.jobs:
            if job.media.url == details.url:
                job.name(details)
        lookup = self._prefetch
        if lookup and lookup.url == details.url and not isinstance(lookup.result, Media):
            self.preview.show_link(details, details.author)

    def _show_followed(self) -> None:
        job = self._followed
        if not job:
            self.preview.clear()
        elif not self._prefetch:
            title = _LOADING if job.title == job.media.url else job.title
            self.preview.show_media(replace(job.media, title=title))

    def _take_spare(self) -> Lookup:
        self._prepare_spare()
        spare, self._spare = self._spare, None
        return spare

    def _prepare_spare(self) -> None:
        """Have a yt-dlp ready for the next link, started with the current tools and settings."""
        if self.engine.missing():
            return
        command = waiting_command(self.engine.paths().base_command(), self._network())
        if self._spare and self._spare.running and self._spare.command == command:
            return
        self._drop_spare()
        self._spare = Lookup("", command, self)

    def _drop_spare(self) -> None:
        if self._spare:
            self._spare.cancel()
            self._spare.deleteLater()
            self._spare = None

    def _on_prefetched(self) -> None:
        self._prepare_spare()
        if isinstance(self._prefetch.result, Media):
            self.preview.show_media(self._prefetch.result)
            self.options.set_media(self._prefetch.result)
        else:  # the download will try again and report the reason
            link = Media(self._prefetch.url, "Details not available")
            if self._quick and self._quick.url == link.url:
                link = self._quick
            self.preview.show_link(link, "The download will try again")

    def _drop_prefetch(self) -> None:
        if self._prefetch:
            self._prefetch.cancel()
            self._prefetch.deleteLater()
            self._prefetch = None

    def _list(self, query: Query, whole: bool = False, repaired: bool = False) -> None:
        self._stop_listing()
        self._listing_query = query
        limited = query.is_channel and not whole
        options = ["--yes-playlist", *(["-I", f"1:{CHANNEL_PREVIEW}"] if limited else [])]
        if not (query.playlist_url or query.is_channel):
            options = ["--no-playlist"]
        self._listing = self._lookup(query, *options)
        again = None if repaired else lambda: self._list(query, whole, repaired=True)
        self._listing.finished.connect(lambda: self._on_listed(again))
        self._set_notice("Loading the list…", busy=True, action=("Stop", self._stop_listing))

    def _stop_listing(self) -> None:
        self._list_again = None
        if self._listing:
            self._listing.cancel()
            self._listing.deleteLater()
            self._listing = None
        self._set_notice("")

    def _on_listed(self, again: Callable[[], None] | None) -> None:
        lookup, self._listing = self._listing, None
        self._set_notice("")
        if isinstance(lookup.result, Collection):
            self._collection = lookup.result
            count = len(lookup.result.entries)
            partial = self._listing_query.is_channel and count == CHANNEL_PREVIEW
            self.collection.show_collection(lookup.result, partial)
            self.collection.show()
            self._share_height()
        elif isinstance(lookup.result, Media):  # another site, where only yt-dlp could tell
            if options := self._read_options():
                self._download_video(lookup.url, options, lookup)
                return
        elif again and may_be_outdated(lookup.error):
            self._list_again = again
            self._set_notice("Updating the tools, then trying again…", busy=True)
            self._repair_tools()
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
        self._offered_links.add(self.url.text().strip())
        try:
            queries = parse_queries(self.url.text())
        except ValueError as error:
            self._set_notice(str(error))
            return
        if len(queries) > 1:
            self._download_links(queries)
            return
        query = queries[0]
        if not query.is_video:
            self._list(query)
            return
        options = self._read_options()
        if not options:
            return
        lookup = None
        if self._prefetch and self._prefetch.url == query.url:
            lookup, self._prefetch = self._prefetch, None
        self._download_video(query.url, options, lookup)
        if query.playlist_url:
            playlist = Query(query.playlist_url, playlist_url=query.playlist_url)
            self._set_notice(
                "This video belongs to a playlist.",
                action=("Load the playlist", lambda: self._list(playlist)),
            )

    def _read_options(self, videos: int = 1) -> DownloadOptions | None:
        """Return None, with an explanation on screen, when the clip is not usable."""
        try:
            options = self.options.options()
            if options.clip and videos > 1:
                raise ValueError("A clip applies to one video at a time.")
        except ValueError as error:
            self._set_notice(str(error))
            return None
        return options

    def _download_links(self, queries: list[Query]) -> None:
        options, folder = self._read_options(len(queries)), Path(self.settings.destination)
        if not options:
            return
        self._save_settings()
        lists = [q for q in queries if not q.is_video and (q.is_channel or q.playlist_url)]
        self.url.setText(" ".join(q.url for q in lists))
        self._typing.stop()
        self._set_notice("Open playlists and channels one at a time." if lists else "")
        self._enqueue(
            [
                Job(Media(q.url, q.url), options, folder, unchecked=not q.is_video)
                for q in queries
                if q not in lists
            ]
        )

    def _download_video(self, url: str, options: DownloadOptions, lookup: Lookup | None) -> None:
        if lookup:
            lookup.finished.disconnect()
        media = Media(url, url)
        if self._quick and self._quick.url == url:
            media = self._quick
        if lookup and isinstance(lookup.result, Media):
            media = replace(lookup.result, url=url)
        folder = Path(self.settings.destination)
        self._save_settings()
        self.url.clear()
        self._set_notice("")
        job = Job(media, options, folder, lookup=lookup)
        self._enqueue([job])
        if job in self.queue.jobs:
            self._followed = job
            job.changed.connect(self._on_followed_changed)
            self._show_followed()

    def _on_followed_changed(self) -> None:
        if self.sender() is self._followed:
            self._show_followed()

    def _download_selection(self) -> None:
        collection, selected = self._collection, self.collection.selected()
        options = self._read_options(len(selected))
        if not options:
            return
        folder, numbering = Path(self.settings.destination), {}
        if not collection.is_search:
            folder /= safe_folder_name(collection.title)
            numbering = {"total": len(collection.entries)}
        jobs = [
            Job(media, options, folder, index=position if numbering else None, **numbering)
            for position, media in selected
        ]
        self._save_settings()
        self._close_collection()
        self.url.clear()
        self._enqueue(jobs)

    def _enqueue(self, jobs: list[Job]) -> None:
        self.options.reset_clip()
        added = self._in_bulk(lambda: self.queue.add(*jobs))
        if added == 1 and self._rows_view.isVisible():
            self._rows[self.queue.jobs[-1]].appear()
        if added < len(jobs):
            self._set_notice("Items already in the queue were skipped.")

    def _close_collection(self) -> None:
        self.collection.hide()
        self._share_height()
        self._collection = None

    def _share_height(self) -> None:
        """In a small window, the list being picked from takes the place of the queue."""
        picking = not self.collection.isHidden()
        self.queue_section.setVisible(not picking or self.height() >= _ROOM_FOR_BOTH)

    def _leave_room(self, scroll_bar: int) -> None:
        self._rows_layout.setContentsMargins(0, 0, _MARGIN - scroll_bar, 0)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        paint_title_bar(self)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        options = self.options.minimumSizeHint().width()
        self.preview.fit(self.width() - 2 * _MARGIN - _COLUMNS_GAP - options)
        self._share_height()

    def _in_bulk(self, action: Callable[[], int | None]) -> int | None:
        """Hide the queue during the action: one layout pass instead of one per row."""
        self._rows_view.hide()
        try:
            return action()
        finally:
            self._rows_view.show()

    def _add_row(self, job: Job) -> None:
        row = JobRow(job, self.thumbnails)
        row.cancel_requested.connect(lambda j: j.cancel())
        row.retry_requested.connect(self.queue.retry)
        row.remove_requested.connect(self.queue.remove)
        self._rows[job] = row
        self._rows_layout.insertWidget(self._rows_layout.count() - 2, row)  # above `empty`

    def _remove_row(self, job: Job) -> None:
        if job is self._followed:
            self._followed = None
            self._start_prefetch()
        row = self._rows.pop(job)
        if self._rows_view.isVisible():
            row.leave()
        else:  # many at once
            self._rows_layout.removeWidget(row)
            row.deleteLater()

    # --- Notifications ----------------------------------------------------------------------

    def _on_idle(self, ended: list[Job]) -> None:
        if self.settings.notify and QApplication.activeWindow() is None:
            self.notifier.show(*summary(ended))
            QApplication.alert(self)

    def _bring_to_front(self) -> None:
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.notifier.dismiss()
            self._pick_up_link()

    # --- New versions -----------------------------------------------------------------------

    def _offer_update(self, version: str) -> None:
        self.update_button.setText(f"Update to {version}")
        self.update_button.setToolTip(
            f"Downloads {APP_NAME} {version}, installs it and opens the app again."
            if self.updater.update.url
            else "Opens the download page."
        )
        self.update_button.setEnabled(True)
        self.update_button.show()

    def _update_app(self) -> None:
        if not self.updater.update.url:  # a portable copy cannot replace itself
            QDesktopServices.openUrl(QUrl(f"{RELEASES}/latest"))
        elif self.updater.path:
            self._install_update()
        else:
            self.update_button.setEnabled(False)
            self.update_button.setText("Updating…")
            self.updater.fetch()

    def _on_update_progress(self, fraction: float) -> None:
        self.update_button.setText(f"Updating {fraction:.0%}")

    def _on_update_ready(self) -> None:
        if not self.queue.active() and not QApplication.activeModalWidget():
            self._install_update()
            return
        self.update_button.setText("Restart to update")
        self.update_button.setToolTip("Unfinished downloads resume when the app opens again.")
        self.update_button.setEnabled(True)

    def _on_update_failed(self, message: str) -> None:
        self.updater.path = None
        self._offer_update(self.updater.update.version)
        self._set_notice(f"The update failed. {message}")

    def _install_update(self) -> None:
        try:
            install_update(self.updater.path, os.getpid(), Path(sys.executable))
        except OSError as error:
            self._on_update_failed(str(error))
            return
        self._updating = True
        self.close()

    # --- Interface state --------------------------------------------------------------------

    def _set_notice(
        self,
        text: str,
        busy: bool = False,
        action: tuple[str, Callable[[], None]] | None = None,
    ) -> None:
        self._notice_about_input = False  # such a notice goes away when the link changes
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
        self.queue_count.setText(f"{done} of {len(jobs)} completed" if jobs else "")
        self.empty.setVisible(not jobs)
        self.cancel_all.setVisible(bool(self.queue.active()))
        self.clear.setVisible(done > 0)

    # --- Actions ----------------------------------------------------------------------------

    def _pick_up_link(self) -> None:
        """Use a YouTube link copied in another app, without replacing anything typed here."""
        if not (self.settings.detect_links and self.isActiveWindow()):
            return
        clipboard = QGuiApplication.clipboard()
        text = clipboard.text().strip()
        if text in self._offered_links or not is_youtube_link(text):
            return
        self._offered_links.add(text)
        if not clipboard.ownsClipboard() and self.url.text() in ("", self._picked_link):
            self._picked_link = text
            self._receive(text)

    def _on_edited(self, text: str) -> None:
        # Pasting by habit over a link that was picked up must not glue the two together.
        if link := self._picked_link and inserted_link(self._picked_link, text):
            self.url.setText(link)

    def _receive(self, text: str) -> None:
        """A pasted or dropped link: start working on it right away."""
        self.url.setText(text.strip())
        self._start_prefetch()

    def _choose_destination(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Save to", self.settings.destination)
        if path:
            self.settings.destination = str(Path(path))
            self.destination.set_text(_shown(self.settings.destination))
            self._save_settings()

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self.settings, self)
        dialog.accepted.connect(self._apply_settings)
        dialog.update_requested.connect(self._update_engine)
        dialog.color_changed.connect(lambda color: apply_theme(self, color))
        dialog.exec()

    def _apply_settings(self) -> None:
        if self.settings.nightly_engine != self.engine.nightly and not self.installer.busy:
            self.engine = Engine(self.engine.root, self.settings.nightly_engine)
            # Later, so that a full update asked from the same dialog goes first.
            QTimer.singleShot(0, lambda: self.installer.start(self.engine, ["yt-dlp"]))
        self._save_settings()
        self._drop_prefetch()  # it used the previous cookies
        self._start_prefetch()
        self._prepare_spare()
        self.queue.pump()

    def _network(self) -> NetworkOptions:
        return NetworkOptions(
            self.settings.rate_limit_kib,
            self.settings.cookies_browser,
            self.settings.cookies_file,
            self.settings.split_downloads,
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
        links = "\n".join(url.toString() for url in data.urls())
        self._receive(links or data.text())

    def closeEvent(self, event) -> None:
        if (active := len(self.queue.active())) and not self._updating:
            answer = QMessageBox.question(
                self,
                "Quit?",
                f"{active} unfinished download(s) will stop now and resume the next time you "
                f"open {APP_NAME}.",
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self._typing.stop()
        self._drop_prefetch()
        self._drop_spare()
        self._stop_listing()
        self.queue.changed.disconnect(self._saving.start)
        self._save_queue()  # before stopping: what is running now must resume next time
        self.queue.shutdown()
        self.notifier.dismiss()
        self._save_settings()
        event.accept()


def _shown(folder: str) -> str:
    return QDir.toNativeSeparators(folder)


def _default_destination() -> str:
    location = QStandardPaths.StandardLocation.DownloadLocation
    return QStandardPaths.writableLocation(location) or str(Path.home())
