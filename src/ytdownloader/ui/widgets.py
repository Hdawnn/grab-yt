"""Composants de la fenêtre principale."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..core.engine import child_environment
from ..core.media import Collection, Media, format_duration, format_size
from ..core.options import (
    AUDIO_FORMATS,
    MP3_BITRATES,
    VIDEO_FORMATS,
    VIDEO_HEIGHTS,
    DownloadOptions,
    Kind,
)
from ..core.settings import Settings
from .downloads import ACTIVE, Job, State


def label(text: str = "", name: str = "") -> QLabel:
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)  # les titres viennent d'Internet
    if name:
        widget.setObjectName(name)
    return widget


class ElidedLabel(QLabel):
    """Texte sur une ligne, tronqué selon la largeur disponible."""

    def __init__(self, text: str = "", name: str = "") -> None:
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setObjectName(name)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._full = ""
        self.set_text(text)

    def set_text(self, text: str) -> None:
        if text != self._full:
            self._full = text
            self.setToolTip(text)
            self._elide()

    def full_text(self) -> str:
        return self._full

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        mode = Qt.TextElideMode.ElideRight
        self.setText(self.fontMetrics().elidedText(self._full, mode, max(self.width(), 40)))


class MediaCard(QFrame):
    """Aperçu de la vidéo analysée."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("card")
        self._thumbnail = label(name="thumb")
        self._thumbnail.setFixedSize(176, 99)
        self._thumbnail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title = label(name="title")
        self.title.setWordWrap(True)
        self.title.setMaximumHeight(44)
        self.details = label(name="muted")
        self.playlist_button = QPushButton("Charger toute la playlist")
        text = QVBoxLayout()
        text.addWidget(self.title)
        text.addWidget(self.details)
        text.addStretch()
        text.addWidget(self.playlist_button, alignment=Qt.AlignmentFlag.AlignLeft)
        layout = QHBoxLayout(self)
        layout.addWidget(self._thumbnail)
        layout.addSpacing(6)
        layout.addLayout(text, 1)

    def show_media(self, media: Media, in_playlist: bool) -> None:
        self.title.setText(media.title)
        best = media.qualities[0][0] if media.qualities else ""
        available = f"jusqu'à {best}" if best else ""
        parts = (media.author, format_duration(media.duration), available)
        self.details.setText("  ·  ".join(p for p in parts if p))
        self._thumbnail.setPixmap(QPixmap())
        self.playlist_button.setVisible(in_playlist)

    def show_thumbnail(self, data: bytes) -> None:
        pixmap = QPixmap()
        if not pixmap.loadFromData(data):
            return
        ratio = self.devicePixelRatioF()
        pixmap = pixmap.scaled(
            self._thumbnail.size() * ratio,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        pixmap.setDevicePixelRatio(ratio)
        self._thumbnail.setPixmap(pixmap)


class CollectionView(QFrame):
    """Sélection des éléments d'une playlist ou d'une recherche."""

    selection_changed = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("card")
        self.title = ElidedLabel(name="title")
        self._toggle = QPushButton()
        self._toggle.clicked.connect(self._toggle_all)
        self.list = QListWidget()
        self.list.setUniformItemSizes(True)
        self.list.itemChanged.connect(self._refresh)
        header = QHBoxLayout()
        header.addWidget(self.title, 1)
        header.addWidget(self._toggle)
        layout = QVBoxLayout(self)
        layout.addLayout(header)
        layout.addWidget(self.list, 1)

    def show_collection(self, collection: Collection) -> None:
        self.title.set_text(f"{collection.title}  ({len(collection.entries)})")
        # Une playlist se prend en entier ; une recherche se choisit.
        state = Qt.CheckState.Unchecked if collection.is_search else Qt.CheckState.Checked
        self.list.blockSignals(True)
        self.list.clear()
        for position, media in enumerate(collection.entries, 1):
            parts = (f"{position}. {media.title}", media.author, format_duration(media.duration))
            item = QListWidgetItem("  ·  ".join(p for p in parts if p))
            item.setData(Qt.ItemDataRole.UserRole, (position, media))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(state)
            self.list.addItem(item)
        self.list.blockSignals(False)
        self._refresh()

    def selected(self) -> list[tuple[int, Media]]:
        return [i.data(Qt.ItemDataRole.UserRole) for i in self._items() if self._checked(i)]

    def _items(self) -> list[QListWidgetItem]:
        return [self.list.item(row) for row in range(self.list.count())]

    @staticmethod
    def _checked(item: QListWidgetItem) -> bool:
        return item.checkState() == Qt.CheckState.Checked

    def _toggle_all(self) -> None:
        full = all(map(self._checked, self._items()))
        self.list.blockSignals(True)
        for item in self._items():
            item.setCheckState(Qt.CheckState.Unchecked if full else Qt.CheckState.Checked)
        self.list.blockSignals(False)
        self._refresh()

    def _refresh(self) -> None:
        count = sum(map(self._checked, self._items()))
        self._toggle.setText(
            "Tout désélectionner" if count == self.list.count() else "Tout sélectionner"
        )
        self.selection_changed.emit(count)


class OptionsPanel(QFrame):
    """Choix du type, du format, de la qualité et des ajouts."""

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.setObjectName("card")
        self._settings = settings
        self._qualities: tuple[tuple[str, int], ...] = ()
        self._video = QPushButton("Vidéo")
        self._audio = QPushButton("Musique / audio")
        group = QButtonGroup(self)
        for button in (self._video, self._audio):
            button.setCheckable(True)
            group.addButton(button)
        (self._audio if settings.kind == Kind.AUDIO else self._video).setChecked(True)
        self.format = QComboBox()
        self.format.setAccessibleName("Format")
        self.quality = QComboBox()
        self.quality.setAccessibleName("Qualité")
        self._hint = label(name="muted")
        self._hint.setWordWrap(True)
        self.metadata = QCheckBox("Métadonnées et miniature")
        self.metadata.setChecked(settings.embed_metadata)
        self.subtitles = QCheckBox("Sous-titres")
        self.subtitles.setChecked(settings.subtitles)
        self.sponsors = QCheckBox("Retirer les segments sponsorisés")
        self.sponsors.setToolTip("Utilise la base communautaire SponsorBlock (YouTube uniquement).")
        self.sponsors.setChecked(settings.skip_sponsors)

        kinds = QHBoxLayout()
        kinds.addWidget(self._video)
        kinds.addWidget(self._audio)
        kinds.addStretch()
        extras = QHBoxLayout()
        for box in (self.metadata, self.subtitles, self.sponsors):
            extras.addWidget(box)
        extras.addStretch()
        layout = QGridLayout(self)
        layout.setColumnStretch(1, 1)
        layout.setColumnStretch(3, 1)
        layout.addLayout(kinds, 0, 0, 1, 4)
        layout.addWidget(label("Format"), 1, 0)
        layout.addWidget(self.format, 1, 1)
        layout.addWidget(label("Qualité"), 1, 2)
        layout.addWidget(self.quality, 1, 3)
        layout.addWidget(self._hint, 2, 0, 1, 4)
        layout.addLayout(extras, 3, 0, 1, 4)

        self._video.toggled.connect(self._refill_formats)
        self.format.currentIndexChanged.connect(self._refill_qualities)
        self._refill_formats()

    @property
    def kind(self) -> Kind:
        return Kind.VIDEO if self._video.isChecked() else Kind.AUDIO

    def set_kind(self, kind: Kind) -> None:
        (self._video if kind is Kind.VIDEO else self._audio).setChecked(True)

    def set_available(self, qualities: tuple[tuple[str, int], ...]) -> None:
        """Limite le choix aux définitions réelles de la vidéo (vide : paliers usuels)."""
        self._qualities = qualities
        self._refill_qualities()

    def options(self) -> DownloadOptions:
        video = self.kind is Kind.VIDEO
        return DownloadOptions(
            kind=self.kind,
            container=self.format.currentData(),
            quality=self.quality.currentData(),
            embed_metadata=self.metadata.isChecked(),
            subtitles=(
                self._settings.subtitle_codes if video and self.subtitles.isChecked() else ()
            ),
            auto_subtitles=self._settings.auto_subtitles,
            skip_sponsors=self.sponsors.isChecked(),
        )

    def store(self) -> None:
        self._settings.kind = str(self.kind)
        if self.kind is Kind.VIDEO:
            self._settings.video_format = self.format.currentData()
        else:
            self._settings.audio_format = self.format.currentData()
        self._settings.embed_metadata = self.metadata.isChecked()
        self._settings.subtitles = self.subtitles.isChecked()
        self._settings.skip_sponsors = self.sponsors.isChecked()

    def _refill_formats(self) -> None:
        video = self.kind is Kind.VIDEO
        formats = VIDEO_FORMATS if video else AUDIO_FORMATS
        preferred = self._settings.video_format if video else self._settings.audio_format
        self.format.blockSignals(True)
        self.format.clear()
        for key, text in formats.items():
            self.format.addItem(text, key)
        self.format.setCurrentIndex(max(self.format.findData(preferred), 0))
        self.format.blockSignals(False)
        self.subtitles.setEnabled(video)
        self._refill_qualities()

    def _refill_qualities(self) -> None:
        container = self.format.currentData()
        previous = self.quality.currentText()
        self.quality.clear()
        self.quality.addItem("Meilleure disponible", None)
        if self.kind is Kind.VIDEO:
            choices = self._qualities or tuple((f"{h}p", h) for h in VIDEO_HEIGHTS)
            for text, height in choices:
                self.quality.addItem(text, height)
        elif container == "mp3":
            for bitrate in MP3_BITRATES:
                self.quality.addItem(f"{bitrate} kbit/s", bitrate)
        self.quality.setCurrentIndex(max(self.quality.findText(previous), 0))
        self.quality.setEnabled(self.quality.count() > 1)
        hints = {
            "mp4": "H.264 jusqu'en 1080p, lu partout. Au-delà, YouTube fournit du VP9 ou de l'AV1.",
            "mkv": "Conserve les meilleures pistes sans contrainte de compatibilité.",
            "webm": "Bascule en MKV si la source ne propose pas de pistes WebM.",
            "mp3": "La source est déjà compressée : 320 kbit/s alourdit sans améliorer.",
            "original": "Meilleure fidélité possible : la piste est copiée telle quelle.",
            "flac": "Fichier volumineux, sans gain : la source est déjà compressée.",
            "wav": "Fichier très volumineux, sans gain : la source est déjà compressée.",
        }
        self._hint.setText(hints.get(container, "Réencodage évité quand la source s'y prête."))


class JobRow(QFrame):
    """Ligne de la file de téléchargements."""

    cancel_requested = Signal(object)
    retry_requested = Signal(object)
    remove_requested = Signal(object)

    def __init__(self, job: Job) -> None:
        super().__init__()
        self.setObjectName("card")
        self.job = job
        self.status = ElidedLabel(name="muted")
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.cancel = self._button("Annuler", lambda: self.cancel_requested.emit(job))
        self.retry = self._button("Reprendre", lambda: self.retry_requested.emit(job))
        self.details = self._button("Détails", self._show_details)
        self.open = self._button("Ouvrir", self._open_file)
        self.folder = self._button("Dossier", self._open_folder)
        self.remove = self._button("Retirer", lambda: self.remove_requested.emit(job))
        text = QVBoxLayout()
        text.setSpacing(4)
        text.addWidget(ElidedLabel(job.media.title, "heading"))
        text.addWidget(self.status)
        text.addWidget(self.bar)
        layout = QHBoxLayout(self)
        layout.addLayout(text, 1)
        for button in self._buttons():
            layout.addWidget(button)
        job.changed.connect(self.refresh)
        self.refresh()

    def _buttons(self) -> tuple[QPushButton, ...]:
        return self.cancel, self.retry, self.details, self.open, self.folder, self.remove

    @staticmethod
    def _button(text: str, action) -> QPushButton:
        button = QPushButton(text)
        button.clicked.connect(action)
        return button

    def refresh(self) -> None:
        job, state = self.job, self.job.state
        self.cancel.setVisible(state in ACTIVE)
        self.retry.setVisible(state in (State.FAILED, State.CANCELLED))
        self.retry.setText("Réessayer" if state is State.FAILED else "Reprendre")
        self.details.setVisible(state is State.FAILED or bool(job.message))
        self.open.setVisible(state is State.DONE)
        self.folder.setVisible(state is State.DONE)
        self.remove.setVisible(state not in ACTIVE)
        self.bar.setVisible(state in (State.RUNNING, State.CANCELLED))
        self.bar.setValue(round(job.tracker.fraction * 1000))
        name = "error" if state is State.FAILED else "muted"
        if self.status.objectName() != name:
            self.status.setObjectName(name)
            self.status.style().polish(self.status)
        self.status.set_text(f"{job.options.label}  ·  {self._status_text()}")

    def _status_text(self) -> str:
        job, tracker = self.job, self.job.tracker
        if job.state is State.QUEUED:
            return "En attente"
        if job.state is State.CANCELLED:
            return f"Annulé à {tracker.fraction:.0%}"
        if job.state is State.FAILED:
            return job.message
        if job.state is State.DONE:
            return job.message or "Terminé"
        if tracker.step:
            return tracker.step
        if not tracker.fraction:
            return "Préparation"
        parts = [f"{tracker.fraction:.0%}"]
        if tracker.speed:
            parts.append(f"{format_size(tracker.speed)}/s")
        if tracker.eta is not None:
            parts.append(f"reste {format_duration(tracker.eta)}")
        return "  ·  ".join(parts)

    def _show_details(self) -> None:
        box = QMessageBox(self.window())
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("Détails")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(self.job.message)
        box.setInformativeText(self.job.tracker.error[:600])
        box.setDetailedText(self.job.log)
        box.exec()

    def _open_file(self) -> None:
        open_path(Path(self.job.tracker.filepath))

    def _open_folder(self) -> None:
        path = Path(self.job.tracker.filepath)
        if sys.platform == "win32" and path.exists():
            # explorer exige cette syntaxe exacte ; un nom de fichier Windows exclut les guillemets.
            subprocess.Popen(f'explorer /select,"{path}"')
        else:
            open_path(path.parent)


def open_path(path: Path) -> None:
    if sys.platform.startswith("linux"):
        try:
            subprocess.Popen(
                ["xdg-open", str(path)],
                env=child_environment(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return
        except OSError:
            pass
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def empty_state() -> QWidget:
    widget = QWidget()
    layout = QVBoxLayout(widget)
    title = label("Colle un lien, ou tape une recherche", "title")
    text = label("Vidéo, playlist, chaîne, Short ou titre YouTube Music.", "muted")
    layout.addStretch()
    for item in (title, text):
        item.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(item)
    layout.addStretch()
    widget.setMinimumSize(QSize(0, 120))
    return widget
