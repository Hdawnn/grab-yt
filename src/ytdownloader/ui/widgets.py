"""Building blocks of the main window."""

from __future__ import annotations

import subprocess
import sys
from functools import cached_property
from pathlib import Path

from PySide6.QtCore import QRect, QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QPainter, QPixmap, QTextLayout, QTextOption
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionButton,
    QStyleOptionViewItem,
    QStylePainter,
    QVBoxLayout,
    QWidget,
)

from ..core.engine import child_environment
from ..core.formats import audio_size, resolutions, video_size
from ..core.media import Collection, Media, format_duration, format_estimate, format_size
from ..core.options import (
    AUDIO_FORMATS,
    GAP,
    MP3_BITRATES,
    VIDEO_FORMATS,
    VIDEO_HEIGHTS,
    DownloadOptions,
    Kind,
    parse_clip,
)
from ..core.settings import Settings
from .downloads import ACTIVE, Job, State
from .motion import Motion, WheelGlide
from .thumbnails import Thumbnail, ThumbnailLoader, draw_thumbnail

_LIST_THUMBNAIL = QSize(112, 63)
_PREVIEW_WIDTHS = 240, 330  # smallest and largest
_ANY_HEIGHT = 16777215  # QWIDGETSIZE_MAX


def label(text: str = "", name: str = "") -> QLabel:
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)  # titles come from the Internet
    if name:
        widget.setObjectName(name)
    return widget


class Button(QPushButton):
    """Its look changes gradually under the mouse, which style sheets cannot do."""

    def __init__(self, text: str = "", name: str = "") -> None:
        super().__init__(text)
        self.setObjectName(name)
        self._hover = 0.0

    @cached_property  # most buttons are never pointed at
    def _fade(self) -> Motion:
        return Motion(self, self._set_hover, 120)

    def _set_hover(self, hover: float) -> None:
        self._hover = hover
        self.update()

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        self._fade.run(self._hover, 1.0)

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self._fade.run(self._hover, 0.0)

    def paintEvent(self, event) -> None:
        if self._hover == self.underMouse():
            super().paintEvent(event)
            return
        painter, option = QStylePainter(self), QStyleOptionButton()
        self.initStyleOption(option)
        option.state &= ~QStyle.StateFlag.State_MouseOver
        painter.drawControl(QStyle.ControlElement.CE_PushButton, option)
        option.state |= QStyle.StateFlag.State_MouseOver
        painter.setOpacity(self._hover)
        painter.drawControl(QStyle.ControlElement.CE_PushButton, option)


def text_button(text: str, name: str = "flat") -> QPushButton:
    """A button without a frame; its text is aligned with the edge on its right."""
    button = Button(text, name)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # a click leaves no focus mark
    return button


class ElidedLabel(QLabel):
    """Text shortened to fit the available width, on one line or more."""

    def __init__(self, text: str = "", name: str = "", lines: int = 1) -> None:
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setObjectName(name)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._full = ""
        self._lines = lines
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
        width = max(self.width(), 40)
        *shown, rest = self._split(width)
        mode = Qt.TextElideMode.ElideRight
        self.setText("\n".join([*shown, self.fontMetrics().elidedText(rest, mode, width)]))

    def _split(self, width: int) -> list[str]:
        """Cut the text between words; the last part holds all that remains."""
        if self._lines == 1:
            return [self._full]
        layout = QTextLayout(self._full, self.font())
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        layout.setTextOption(option)
        layout.beginLayout()
        starts = []
        while len(starts) < self._lines and (line := layout.createLine()).isValid():
            line.setLineWidth(width)
            starts.append(line.textStart())
        layout.endLayout()
        ends = [*starts[1:], None]
        return [self._full[a:b].rstrip() for a, b in zip(starts, ends, strict=True)] or [""]


def join(*parts: str) -> str:
    return GAP.join(part for part in parts if part)


class PreviewPanel(QWidget):
    """Shows the video behind the link, before it is downloaded."""

    def __init__(self, loader: ThumbnailLoader, parent: QWidget) -> None:
        super().__init__(parent)  # from the start, as its height depends on the style
        self.picture = Thumbnail(loader, _PREVIEW_WIDTHS[1])
        self.title = ElidedLabel(name="video", lines=2)
        self.author = ElidedLabel(name="muted")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        layout.addWidget(self.picture)
        layout.addSpacing(5)
        layout.addWidget(self.title)
        layout.addWidget(self.author)
        layout.addStretch()
        # Room for two lines from the start, so that the window never moves.
        self.title.ensurePolished()
        self.title.setText("\n")
        self._text_height = layout.sizeHint().height() - self.picture.height()
        self.fit(_PREVIEW_WIDTHS[1])
        self.clear()

    def fit(self, width: int) -> None:
        """Use the width left by the options, within reason."""
        smallest, largest = _PREVIEW_WIDTHS
        self.picture.set_width(min(max(width, smallest), largest))
        self.setFixedSize(self.picture.width(), self.picture.height() + self._text_height)

    def clear(self) -> None:
        self._show("No video yet", "Paste a link to see it here")

    def show_link(self, media: Media, details: str) -> None:
        """Only the link is known: its picture can already be shown."""
        self._show(media.title, details, media.preview)

    def show_media(self, media: Media) -> None:
        duration = format_duration(media.duration)
        self._show(media.title, media.author, media.thumbnail, media.preview, badge=duration)

    def _show(self, title: str, details: str, *pictures: str, badge: str = "") -> None:
        self.title.set_text(title)
        self.author.set_text(details)
        self.picture.show_picture(*pictures, badge=badge)


class _MediaDelegate(QStyledItemDelegate):
    """Adds the thumbnail to the items that are on screen, and only to those."""

    def __init__(self, loader: ThumbnailLoader, parent: QWidget) -> None:
        super().__init__(parent)
        self._loader = loader

    def initStyleOption(self, option, index) -> None:
        super().initStyleOption(option, index)
        _, media = index.data(Qt.ItemDataRole.UserRole)
        ratio = option.widget.devicePixelRatioF()
        canvas = QPixmap(_LIST_THUMBNAIL * ratio)
        canvas.setDevicePixelRatio(ratio)
        canvas.fill(Qt.GlobalColor.transparent)
        painter = QPainter(canvas)
        area = QRectF(0, 0, _LIST_THUMBNAIL.width(), _LIST_THUMBNAIL.height())
        picture = self._loader.get(media.preview)
        draw_thumbnail(painter, area, picture, format_duration(media.duration), option.palette)
        painter.end()
        option.features |= QStyleOptionViewItem.ViewItemFeature.HasDecoration
        option.decorationSize = _LIST_THUMBNAIL
        option.icon = QIcon(canvas)
        option.icon.addPixmap(canvas, QIcon.Mode.Selected)


class CollectionView(QFrame):
    """Picks items from a playlist, a channel or search results."""

    download_requested = Signal()
    load_all_requested = Signal()
    closed = Signal()

    def __init__(self, loader: ThumbnailLoader) -> None:
        super().__init__()
        self.title = ElidedLabel(name="title")
        self.load_all = text_button("Load all videos")
        self.load_all.clicked.connect(self.load_all_requested)
        self._toggle = text_button("")
        self._toggle.clicked.connect(self._toggle_all)
        close = text_button("Close")
        close.clicked.connect(self.closed)
        self.download = Button(name="primary")
        self.download.clicked.connect(self.download_requested)
        self.list = QListWidget()
        self.list.setUniformItemSizes(True)
        self.list.setIconSize(_LIST_THUMBNAIL)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        WheelGlide(self.list)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setItemDelegate(_MediaDelegate(loader, self.list))
        loader.loaded.connect(self.list.viewport().update)
        self.list.itemChanged.connect(self._refresh)
        header = QHBoxLayout()
        header.setSpacing(0)
        header.addWidget(self.title, 1)
        for button in (self.load_all, self._toggle, close):
            header.addWidget(button)
        header.addSpacing(18)
        header.addWidget(self.download)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addLayout(header)
        layout.addWidget(self.list, 1)
        self.setMinimumHeight(190)

    def show_collection(self, collection: Collection, partial: bool = False) -> None:
        count = len(collection.entries)
        self.title.set_text(f"{collection.title}  ({f'latest {count}' if partial else count})")
        self.load_all.setVisible(partial)
        # A playlist is taken whole; search results are picked one by one.
        state = Qt.CheckState.Unchecked if collection.is_search else Qt.CheckState.Checked
        self.list.blockSignals(True)
        self.list.clear()
        for position, media in enumerate(collection.entries, 1):
            item = QListWidgetItem(f"{position}. {media.title}\n{media.author}")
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
        self._toggle.setText("Select none" if count == self.list.count() else "Select all")
        self.download.setText(f"Download {count}" if count else "Download")
        self.download.setEnabled(count > 0)


class OptionsPanel(QWidget):
    """Chooses the type, format, quality and extras."""

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self._settings = settings
        self._media = Media("", "")  # the video these options will apply to, once known
        self._video = Button("Video", "tab")
        self._audio = Button("Music / audio", "tab")
        group = QButtonGroup(self)
        for button in (self._video, self._audio):
            button.setCheckable(True)
            group.addButton(button)
        (self._audio if settings.kind == Kind.AUDIO else self._video).setChecked(True)
        self.format = QComboBox()
        self.format.setAccessibleName("Format")
        self.quality = QComboBox()
        self.quality.setAccessibleName("Quality")
        self.metadata = QCheckBox("Metadata and thumbnail")
        self.metadata.setChecked(settings.embed_metadata)
        self.subtitles = QCheckBox("Subtitles")
        self.subtitles.setChecked(settings.subtitles)
        self.sponsors = QCheckBox("Remove sponsored segments")
        self.sponsors.setToolTip("Uses the community SponsorBlock database (YouTube only).")
        self.sponsors.setChecked(settings.skip_sponsors)

        self.clip = QCheckBox("Clip only, from")
        self.clip.setToolTip("Downloads a part of one video. Times look like 1:20 or 1:02:03.")
        self.clip_start = self._time_field("0:00", "Clip start")
        self.clip_end = self._time_field("end", "Clip end")

        kinds = QHBoxLayout()
        kinds.addWidget(self._video)
        kinds.addWidget(self._audio)
        kinds.addStretch()
        extras = QHBoxLayout()
        for box in (self.metadata, self.subtitles, self.sponsors):
            extras.addWidget(box)
        extras.addStretch()
        clip = QHBoxLayout()
        for widget in (self.clip, self.clip_start, label("to"), self.clip_end):
            clip.addWidget(widget)
        clip.addStretch()
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        kinds.setSpacing(22)
        extras.setSpacing(14)
        clip.setSpacing(10)
        layout.setVerticalSpacing(16)
        layout.setHorizontalSpacing(12)
        layout.setColumnStretch(1, 1)
        layout.setColumnStretch(3, 1)
        layout.addLayout(kinds, 0, 0, 1, 4)
        layout.addWidget(label("Format"), 1, 0)
        layout.addWidget(self.format, 1, 1)
        layout.addWidget(label("Quality"), 1, 2)
        layout.addWidget(self.quality, 1, 3)
        layout.addLayout(extras, 2, 0, 1, 4)
        layout.addLayout(clip, 3, 0, 1, 4)

        self._video.toggled.connect(self._refill_formats)
        self.clip.toggled.connect(self._refill_formats)
        self.format.currentIndexChanged.connect(self._on_format_chosen)
        self.quality.activated.connect(self._on_quality_chosen)
        self._refill_formats()

    @property
    def kind(self) -> Kind:
        return Kind.VIDEO if self._video.isChecked() else Kind.AUDIO

    def set_kind(self, kind: Kind) -> None:
        (self._video if kind is Kind.VIDEO else self._audio).setChecked(True)

    def set_media(self, media: Media | None) -> None:
        """Offer what this video really has; None when that is unknown."""
        media = media or Media("", "")
        if media != self._media:
            self._media = media
            self._refill_qualities()

    def reset_clip(self) -> None:
        """A clip belongs to one video: it must not shorten the next one."""
        self.clip.setChecked(False)
        self.clip_start.clear()
        self.clip_end.clear()

    @staticmethod
    def _time_field(placeholder: str, name: str) -> QLineEdit:
        field = QLineEdit()
        field.setPlaceholderText(placeholder)
        field.setAccessibleName(name)
        field.setFixedWidth(84)
        return field

    def options(self) -> DownloadOptions:
        """Raise ValueError when the clip times are not usable."""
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
            clip=(
                parse_clip(self.clip_start.text(), self.clip_end.text())
                if self.clip.isChecked()
                else None
            ),
            detailed_name=self._settings.detailed_names,
        )

    def store(self) -> None:
        self._settings.kind = str(self.kind)
        self._settings.embed_metadata = self.metadata.isChecked()
        self._settings.subtitles = self.subtitles.isChecked()
        self._settings.skip_sponsors = self.sponsors.isChecked()

    def _on_format_chosen(self) -> None:
        # Remembered at once: refilling the list for another type or a clip loses the choice.
        if self.kind is Kind.VIDEO:
            self._settings.video_format = self.format.currentData()
        else:
            self._settings.audio_format = self.format.currentData()
        self._refill_qualities()

    def _on_quality_chosen(self) -> None:
        # Only a choice made by the user is remembered, not what the current video limits it to.
        value = self.quality.currentData() or 0
        if self.kind is Kind.VIDEO:
            # An ultra-wide 1080p video is 804 pixels high: remember what is meant by it.
            usual = (height for height in reversed(VIDEO_HEIGHTS) if height >= value)
            self._settings.video_quality = next(usual, value) if value else 0
        elif self.format.currentData() == "mp3":
            self._settings.audio_quality = value

    def _refill_formats(self) -> None:
        video = self.kind is Kind.VIDEO
        clip = self.clip.isChecked()
        formats = VIDEO_FORMATS if video else AUDIO_FORMATS
        if video and clip:
            formats = {"mp4": VIDEO_FORMATS["mp4"]}
        preferred = self._settings.video_format if video else self._settings.audio_format
        self.format.blockSignals(True)
        self.format.clear()
        for key, text in formats.items():
            self.format.addItem(text, key)
        self.format.setCurrentIndex(max(self.format.findData(preferred), 0))
        self.format.blockSignals(False)
        self.format.setEnabled(self.format.count() > 1)
        self.subtitles.setEnabled(video and not clip)
        self.sponsors.setEnabled(not clip)
        self.clip_start.setEnabled(clip)
        self.clip_end.setEnabled(clip)
        self._refill_qualities()

    def _refill_qualities(self) -> None:
        container = self.format.currentData()
        choices, wanted = [], self._settings.audio_quality
        if self.kind is Kind.VIDEO:
            known = resolutions(self._media.tracks, container)
            choices = [(f"{h}p" if known else f"Up to {h}p", h) for h in known or VIDEO_HEIGHTS]
            wanted = self._settings.video_quality
        elif container == "mp3":
            choices = [(f"{bitrate} kbps", bitrate) for bitrate in MP3_BITRATES]
        self.quality.clear()
        size = self._estimate(container, None)
        self.quality.addItem(f"Best, {size}" if size else "Best available", None)
        for text, value in choices:
            size = self._estimate(container, value)
            self.quality.addItem(f"{text}, {size}" if size else text, value)
        if choices and wanted:
            # Same rule as yt-dlp: the largest one within the limit, or else the smallest.
            values = [value for _, value in choices]
            closest = next((value for value in values if value <= wanted), values[-1])
            self.quality.setCurrentIndex(self.quality.findData(closest))
        self.quality.setEnabled(self.quality.count() > 1)
        hints = {
            "mp4": "H.264 up to 1080p, plays everywhere. Above that, YouTube uses VP9 or AV1.",
            "mkv": "Keeps the best tracks, whatever their codec.",
            "webm": "Falls back to MKV when the source has no WebM tracks.",
            "mp3": "The source is already compressed: 320 kbps adds size, not quality.",
            "original": "Highest fidelity: the track is copied as is.",
            "flac": "Large file with no gain: the source is already compressed.",
            "wav": "Very large file with no gain: the source is already compressed.",
        }
        hint = hints.get(container, "Copied without re-encoding when possible.")
        if self.clip.isChecked() and self.kind is Kind.VIDEO:
            hint = "Video clips are saved as MP4, the format that can be cut at the exact time."
        self.format.setToolTip(hint)

    def _estimate(self, container: str, quality: int | None) -> str:
        """Size of the file, when the site tells enough; a clip cannot be predicted."""
        tracks = self._media.tracks
        if self.clip.isChecked() or not tracks:
            return ""
        if self.kind is Kind.VIDEO:
            return format_estimate(video_size(tracks, container, quality))
        return format_estimate(audio_size(tracks, container, quality, self._media.duration))


class JobRow(QFrame):
    """A row of the download queue."""

    cancel_requested = Signal(object)
    retry_requested = Signal(object)
    remove_requested = Signal(object)

    def __init__(self, job: Job, loader: ThumbnailLoader) -> None:
        super().__init__()
        self.setObjectName("row")
        # A lone row stays under the title instead of filling the window.
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.job = job
        self.picture = Thumbnail(loader, 110)
        self.picture.clicked.connect(self._open_file)
        self.title = ElidedLabel(name="heading")
        self.source = ElidedLabel(name="detail")
        self.status = ElidedLabel(name="detail")
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self._glide = Motion(self, self.bar.setValue, 250)
        self.cancel = self._button("Cancel", lambda: self.cancel_requested.emit(job))
        self.retry = self._button("Resume", lambda: self.retry_requested.emit(job))
        self.details = self._button("Details", self._show_details)
        self.open = self._button("Open", self._open_file)
        self.folder = self._button("Folder", self._open_folder)
        self.remove = self._button("Remove", lambda: self.remove_requested.emit(job))
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addStretch()
        for widget in (self.title, self.source, self.status, self.bar):
            text.addWidget(widget)
        text.insertSpacing(text.count() - 1, 5)
        text.addStretch()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 9, 0, 9)
        layout.setSpacing(0)
        layout.addWidget(self.picture)
        layout.addSpacing(16)
        layout.addLayout(text, 1)
        for button in self._buttons():
            layout.addWidget(button)
        for button in (self.details, self.folder, self.remove):
            button.setObjectName("quiet")
        job.changed.connect(self.refresh)
        self.refresh()

    def appear(self) -> None:
        """Open up instead of pushing the other rows at once."""
        self.parentWidget().layout().activate()  # gives the row its full size
        opening = self._resizing()
        opening.finished.connect(self._settle)
        opening.run(0, self.sizeHint().height())

    def leave(self) -> None:
        """Close, then go away for good."""
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        closing = self._resizing()
        closing.finished.connect(self.deleteLater)
        closing.run(self.height(), 0)

    def _resizing(self) -> Motion:
        self._arrange_whole()
        return Motion(self, self.setMaximumHeight)

    def _arrange_whole(self) -> None:
        """Keep the content at its full size, to be uncovered rather than squeezed."""
        layout = self.layout()
        layout.setEnabled(True)
        layout.update()
        layout.activate()  # takes what was just shown or hidden into account
        top, height = self.contentsRect().top(), layout.sizeHint().height()
        layout.setGeometry(QRect(0, top, self.width(), height))
        layout.setEnabled(False)

    def _settle(self) -> None:
        self.setMaximumHeight(_ANY_HEIGHT)
        self.layout().setEnabled(True)
        self.layout().activate()

    def _buttons(self) -> tuple[QPushButton, ...]:
        return self.cancel, self.retry, self.details, self.open, self.folder, self.remove

    @staticmethod
    def _button(text: str, action) -> QPushButton:
        button = text_button(text)
        button.clicked.connect(action)
        return button

    def refresh(self) -> None:
        job, state = self.job, self.job.state
        self.title.set_text(job.title)
        self.source.set_text(join(job.media.author, job.options.label))
        self.picture.show_picture(job.media.preview, badge=format_duration(job.media.duration))
        self.picture.set_playable(state is State.DONE)
        self.cancel.setVisible(state in ACTIVE)
        self.retry.setVisible(state in (State.FAILED, State.CANCELLED))
        self.retry.setText("Try again" if state is State.FAILED else "Resume")
        self.details.setVisible(state not in ACTIVE and bool(job.message))
        self.open.setVisible(state is State.DONE)
        self.folder.setVisible(state is State.DONE)
        self.remove.setVisible(state not in ACTIVE)
        self.bar.setVisible(state in (State.RUNNING, State.CANCELLED))
        # Until the first bytes arrive, the bar moves by itself to show that work goes on.
        length = 0 if state is State.RUNNING and not job.tracker.fraction else 1000
        if self.bar.maximum() != length:
            self.bar.setRange(0, length)
        self._show_progress(round(job.tracker.fraction * 1000))
        names = {State.FAILED: "error", State.RUNNING: "status"}
        name = names.get(state, "detail")
        if self.status.objectName() != name:
            self.status.setObjectName(name)
            self.status.style().polish(self.status)
        self.status.set_text(self._status_text())
        if not self.layout().isEnabled():
            self._arrange_whole()

    def _show_progress(self, value: int) -> None:
        shown = self.bar.value()
        if self._glide.running and value == self._glide.endValue():
            return
        if self.bar.isVisible() and 0 <= shown < value:
            self._glide.run(shown, value)
        else:
            self._glide.stop()
            self.bar.setValue(value)

    def _status_text(self) -> str:
        job, tracker = self.job, self.job.tracker
        if job.state is State.QUEUED:
            return job.message or "Waiting"
        if job.state is State.CANCELLED:
            return f"Cancelled at {tracker.fraction:.0%}"
        if job.state is State.FAILED:
            return job.message
        if job.state is State.DONE:
            return job.message or "Done"
        if tracker.step:
            return tracker.step
        if not tracker.fraction:
            return "Starting the download" if tracker.title else "Fetching video info"
        parts = [f"{tracker.fraction:.0%}"]
        if tracker.speed:
            parts.append(f"{format_size(tracker.speed)}/s")
        if tracker.eta is not None:
            parts.append(f"{format_duration(tracker.eta)} left")
        return join(*parts)

    def _show_details(self) -> None:
        box = QMessageBox(self.window())
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("Details")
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
            # explorer needs this exact syntax; Windows file names cannot contain quotes.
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
