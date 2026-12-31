"""Fenêtre principale : orchestre l'analyse, les options et la file."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt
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
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME
from ..core.engine import Engine
from ..core.errors import explain
from ..core.media import Collection, Media, is_video_inside_playlist, normalize_query
from ..core.options import NetworkOptions, safe_folder_name
from ..core.settings import Settings
from .background import EngineInstaller, ThumbnailLoader
from .downloads import DownloadQueue, Job, State
from .process import Analysis
from .settings_dialog import SettingsDialog
from .widgets import (
    CollectionView,
    ElidedLabel,
    JobRow,
    MediaCard,
    OptionsPanel,
    empty_state,
    label,
)


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings, settings_path: Path, engine: Engine) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(860, 760)
        self.setMinimumSize(700, 560)
        self.setAcceptDrops(True)
        self.settings, self._settings_path, self.engine = settings, settings_path, engine
        if not settings.destination:
            settings.destination = _default_destination()
        self._analysis: Analysis | None = None
        self._result: Media | Collection | None = None
        self._source = ""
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
        self._thumbnails = ThumbnailLoader(self)
        self._thumbnails.loaded.connect(self._on_thumbnail)

        self._build()
        self._prepare_engine()

    # --- Construction -----------------------------------------------------------------------

    def _build(self) -> None:
        self.url = QLineEdit()
        self.url.setObjectName("url")
        self.url.setPlaceholderText("https://www.youtube.com/watch?v=…  ou mots-clés")
        self.url.setAccessibleName("Lien ou recherche")
        self.url.setClearButtonEnabled(True)
        self.url.returnPressed.connect(self.analyze)
        paste = QPushButton("Coller")
        paste.clicked.connect(self._paste)
        self.analyze_button = QPushButton("Analyser")
        self.analyze_button.setObjectName("primary")
        self.analyze_button.clicked.connect(self._analyze_or_cancel)
        settings = QPushButton("Réglages")
        settings.clicked.connect(self._open_settings)
        top = QHBoxLayout()
        top.addWidget(self.url, 1)
        for button in (paste, self.analyze_button, settings):
            top.addWidget(button)

        self.notice = label(name="muted")
        self.notice.setWordWrap(True)
        self.notice_bar = QProgressBar()
        self.notice_bar.setTextVisible(False)
        self.retry_engine = QPushButton("Réessayer")
        self.retry_engine.clicked.connect(self._prepare_engine)
        notice_row = QHBoxLayout()
        notice_row.addWidget(self.notice, 1)
        notice_row.addWidget(self.notice_bar, 1)
        notice_row.addWidget(self.retry_engine)

        self.card = MediaCard()
        self.card.playlist_button.clicked.connect(lambda: self.analyze(whole_playlist=True))
        self.collection = CollectionView()
        self.collection.selection_changed.connect(self._refresh_download_button)
        self.stack = QStackedWidget()
        for page in (empty_state(), self.card, self.collection):
            self.stack.addWidget(page)

        self.options = OptionsPanel(self.settings)
        self.destination = ElidedLabel(self.settings.destination, "muted")
        change = QPushButton("Changer…")
        change.clicked.connect(self._choose_destination)
        self.download_button = QPushButton("Télécharger")
        self.download_button.setObjectName("primary")
        self.download_button.clicked.connect(self.download)
        action = QHBoxLayout()
        action.addWidget(label("Dossier"))
        action.addWidget(self.destination, 1)
        action.addWidget(change)
        action.addWidget(self.download_button)

        self.queue_title = label("Téléchargements", "heading")
        self.cancel_all = QPushButton("Tout annuler")
        self.cancel_all.clicked.connect(lambda: self._in_bulk(self.queue.cancel_all))
        self.clear = QPushButton("Effacer les terminés")
        self.clear.clicked.connect(lambda: self._in_bulk(self.queue.clear_finished))
        queue_header = QHBoxLayout()
        queue_header.addWidget(self.queue_title, 1)
        queue_header.addWidget(self.cancel_all)
        queue_header.addWidget(self.clear)
        self._rows_view = QWidget()
        self._rows_view.setObjectName("plain")
        self._rows_layout = QVBoxLayout(self._rows_view)
        self._rows_layout.setContentsMargins(0, 0, 6, 0)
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
        layout.addWidget(self.stack, 2)
        layout.addWidget(self.options)
        layout.addLayout(action)
        layout.addLayout(queue_header)
        layout.addWidget(scroll, 3)
        self.setCentralWidget(central)
        QShortcut(QKeySequence("Ctrl+L"), self, self.url.setFocus)
        self._set_notice("")
        self._refresh_download_button()
        self._refresh_queue()

    # --- Outils externes --------------------------------------------------------------------

    def _prepare_engine(self) -> None:
        missing = self.engine.missing()
        if missing:
            self._set_notice("Première installation des outils (environ 150 Mo)…", busy=True)
            self.installer.start(self.engine, missing)
        elif self.engine.update_due():
            self.installer.start(self.engine, ["yt-dlp"])  # discret, l'application reste utilisable
        self._refresh_analyze_button()

    def _on_engine_progress(self, name: str, fraction: float) -> None:
        self._set_notice(f"Téléchargement de {name}…", busy=True)
        self.notice_bar.setRange(0, 1000 if fraction >= 0 else 0)
        self.notice_bar.setValue(round(max(fraction, 0) * 1000))

    def _on_engine_ready(self, changed: list[str]) -> None:
        self._set_notice(f"Outils à jour : {', '.join(changed)}." if changed else "")
        self._refresh_analyze_button()

    def _on_engine_failed(self, message: str) -> None:
        missing = bool(self.engine.missing())
        # Un échec de mise à jour laisse la version installée en service.
        self._set_notice(message if missing else f"Mise à jour reportée. {message}")
        self.retry_engine.setVisible(missing)
        self._refresh_analyze_button()

    def _update_engine(self) -> None:
        names = sorted({*self.engine.installed(), *self.engine.missing()})
        self._set_notice("Recherche de mises à jour…", busy=True)
        self.installer.start(self.engine, names)

    # --- Analyse ----------------------------------------------------------------------------

    def _analyze_or_cancel(self) -> None:
        if self._analysis:
            self._stop_analysis()
            self._set_notice("")
        else:
            self.analyze()

    def analyze(self, whole_playlist: bool = False) -> None:
        if self.engine.missing():
            return
        try:
            query = self._source if whole_playlist else normalize_query(self.url.text())
        except ValueError as error:
            self._set_notice(str(error))
            return
        self._stop_analysis()
        self._source = query
        scope = "--yes-playlist" if whole_playlist else "--no-playlist"
        command = [*self.engine.paths().base_command(), *self._network().args()]
        command += ["--dump-single-json", "--flat-playlist", scope, "--", query]
        self._set_notice("Analyse en cours…", busy=True)
        self._analysis = Analysis(command, self)
        self._analysis.succeeded.connect(self._on_analyzed)
        self._analysis.failed.connect(self._on_analysis_failed)
        self._refresh_analyze_button()

    def _stop_analysis(self) -> None:
        if self._analysis:
            self._analysis.cancel()
            self._end_analysis()

    def _end_analysis(self) -> None:
        self._analysis.deleteLater()
        self._analysis = None
        self._refresh_analyze_button()

    def _on_analyzed(self, result: Media | Collection) -> None:
        self._end_analysis()
        self._set_notice("")
        self._result = result
        if isinstance(result, Collection):
            self.collection.show_collection(result)
            self.stack.setCurrentWidget(self.collection)
            self.options.set_available(())
        else:
            self.card.show_media(result, is_video_inside_playlist(self._source))
            self.stack.setCurrentWidget(self.card)
            self.options.set_available(result.qualities)
            if result.thumbnail:
                self._thumbnails.load(result.thumbnail)
            if result.is_live:
                self._set_notice("Direct en cours : attends la fin de la diffusion.")
        self._refresh_download_button()

    def _on_analysis_failed(self, raw: str) -> None:
        self._end_analysis()
        self._set_notice(explain(raw.removeprefix("ERROR:").strip()))
        self.notice.setToolTip(raw)

    def _on_thumbnail(self, url: str, data: bytes) -> None:
        if isinstance(self._result, Media) and self._result.thumbnail == url:
            self.card.show_thumbnail(data)

    # --- Téléchargement ---------------------------------------------------------------------

    def download(self) -> None:
        options, folder = self.options.options(), Path(self.settings.destination)
        self._save_settings()
        if isinstance(self._result, Media):
            jobs = [Job(self._result, options, folder)]
        elif isinstance(self._result, Collection):
            jobs = self._collection_jobs(self._result, options, folder)
        else:
            return
        added = self._in_bulk(lambda: self.queue.add(*jobs))
        if added < len(jobs):
            self._set_notice("Les éléments déjà en file ont été ignorés.")

    def _collection_jobs(self, collection: Collection, options, folder: Path) -> list[Job]:
        selected = self.collection.selected()
        if collection.is_search:
            return [Job(media, options, folder) for _, media in selected]
        folder /= safe_folder_name(collection.title)
        total = len(collection.entries)
        return [Job(m, options, folder, index=position, total=total) for position, m in selected]

    def _in_bulk(self, action: Callable[[], int | None]) -> int | None:
        """Masque la file le temps de l'action : une seule mise en page au lieu d'une par ligne."""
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

    # --- État de l'interface ----------------------------------------------------------------

    def _set_notice(self, text: str, busy: bool = False) -> None:
        self.notice.setText(text)
        self.notice.setToolTip("")
        self.notice.setVisible(bool(text))
        self.notice_bar.setRange(0, 0)
        self.notice_bar.setVisible(busy)
        self.retry_engine.setVisible(False)

    def _refresh_analyze_button(self) -> None:
        self.analyze_button.setText("Arrêter" if self._analysis else "Analyser")
        self.analyze_button.setEnabled(not self.engine.missing())

    def _refresh_download_button(self) -> None:
        text, enabled = "Télécharger", False
        if isinstance(self._result, Media):
            enabled = not self._result.is_live
        elif isinstance(self._result, Collection):
            count = len(self.collection.selected())
            text, enabled = f"Télécharger ({count})", count > 0
        self.download_button.setText(text)
        self.download_button.setEnabled(enabled)

    def _refresh_queue(self) -> None:
        jobs = self.queue.jobs
        done = sum(j.state is State.DONE for j in jobs)
        suffix = f"  ·  {done}/{len(jobs)} terminés" if jobs else ""
        self.queue_title.setText(f"Téléchargements{suffix}")
        self.cancel_all.setVisible(bool(self.queue.active()))
        self.clear.setVisible(done > 0)

    # --- Actions ----------------------------------------------------------------------------

    def _paste(self) -> None:
        self.url.setText(QGuiApplication.clipboard().text().strip())
        self.analyze()

    def _choose_destination(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Dossier", self.settings.destination)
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
            self._set_notice(f"Réglages non enregistrés : {error}")

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls() or event.mimeData().hasText():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        data = event.mimeData()
        self.url.setText(data.urls()[0].toString() if data.hasUrls() else data.text().strip())
        event.acceptProposedAction()
        self.analyze()

    def closeEvent(self, event) -> None:
        if active := len(self.queue.active()):
            answer = QMessageBox.question(
                self,
                "Quitter ?",
                f"{active} téléchargement(s) en cours seront abandonnés et leurs fichiers "
                "partiels supprimés.",
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        if self._analysis:
            self._analysis.cancel()
            self._analysis.wait()
        self.queue.shutdown()
        self._save_settings()
        event.accept()


def _default_destination() -> str:
    location = QStandardPaths.StandardLocation.DownloadLocation
    return QStandardPaths.writableLocation(location) or str(Path.home())
