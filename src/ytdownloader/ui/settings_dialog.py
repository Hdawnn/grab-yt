"""Settings dialog."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..core.settings import BROWSERS, DEFAULT_COLOR, Settings
from .color_picker import ColorPicker
from .theme import paint_title_bar
from .widgets import label


class SettingsDialog(QDialog):
    update_requested = Signal()
    color_changed = Signal(str)  # shown at once, and put back if the dialog is cancelled

    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(580)
        self._settings = settings

        self.color = QPushButton()
        self.color.setAccessibleName("Window color")
        self.color.setIconSize(QSize(18, 18))
        self.color.clicked.connect(self._pick_color)
        self._color = settings.color
        self._show_color()
        self._repaint = QTimer(self)  # the handle moves faster than the windows can follow
        self._repaint.setSingleShot(True)
        self._repaint.setInterval(30)
        self._repaint.timeout.connect(lambda: self.color_changed.emit(self._color))
        self.parallel = QSpinBox()
        self.parallel.setRange(1, 8)
        self.parallel.setValue(settings.parallel_downloads)
        self.rate = QSpinBox()
        self.rate.setRange(0, 1_000_000)
        self.rate.setSingleStep(500)
        self.rate.setSuffix(" KiB/s")
        self.rate.setSpecialValueText("Unlimited")
        self.rate.setValue(settings.rate_limit_kib)
        self.rate.setToolTip("Applies to each download.")
        self.split = QCheckBox("Download YouTube files in pieces (experimental)")
        self.split.setChecked(settings.split_downloads)
        self.split.setToolTip("Can be faster, but YouTube may refuse it. Needs no speed limit.")
        self.detailed_names = QCheckBox("Add the resolution and video ID to file names")
        self.detailed_names.setChecked(settings.detailed_names)
        self.notify = QCheckBox("Notify me when downloads finish")
        self.notify.setChecked(settings.notify)
        self.detect_links = QCheckBox("Pick up YouTube links copied in another app")
        self.detect_links.setChecked(settings.detect_links)
        self.languages = QLineEdit(settings.subtitle_languages)
        self.languages.setPlaceholderText("en, fr")
        self.auto_subtitles = QCheckBox("Include automatically generated subtitles")
        self.auto_subtitles.setChecked(settings.auto_subtitles)
        self.browser = QComboBox()
        self.browser.addItem("None", "")
        for name in BROWSERS:
            self.browser.addItem(name.capitalize(), name)
        self.browser.setCurrentIndex(max(self.browser.findData(settings.cookies_browser), 0))
        self.cookies = QLineEdit(settings.cookies_file)
        self.cookies.setPlaceholderText("Optional, used instead of the browser")
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        cookies_row = QHBoxLayout()
        cookies_row.setSpacing(8)
        cookies_row.addWidget(self.cookies, 1)
        cookies_row.addWidget(browse)
        self.nightly = QCheckBox("Daily yt-dlp builds (faster YouTube fixes)")
        self.nightly.setChecked(settings.nightly_engine)
        update = QPushButton("Update tools")
        update.clicked.connect(self._update)

        form = QFormLayout()
        form.setHorizontalSpacing(20)
        form.setVerticalSpacing(8)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignVCenter)
        form.addRow("Color", _on_the_left(self.color))
        form.addRow("Parallel downloads", self.parallel)
        form.addRow("Speed limit", self.rate)
        form.addRow("", self.split)
        form.addRow("", self.detailed_names)
        form.addRow("", self.notify)
        form.addRow("", self.detect_links)
        form.addRow("Subtitle languages", self.languages)
        form.addRow("", self.auto_subtitles)
        form.addRow("Browser cookies", self.browser)
        form.addRow("Cookies file", cookies_row)
        self._about_cookies = self._note()
        form.addRow("", self._about_cookies)
        form.addRow("Engine", self.nightly)
        form.addRow("", _on_the_left(update))
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        for kind, text in (
            (QDialogButtonBox.StandardButton.Save, "Save"),
            (QDialogButtonBox.StandardButton.Cancel, "Cancel"),
        ):
            buttons.button(kind).setText(text)
            buttons.button(kind).setIcon(QIcon())
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 18)
        layout.setSpacing(16)
        layout.addLayout(form)
        bottom = QHBoxLayout()
        bottom.addWidget(label(f"Version {__version__}", "muted"), 1)
        bottom.addWidget(buttons)
        layout.addLayout(bottom)

    def _pick_color(self) -> None:
        picker = ColorPicker(self._color, DEFAULT_COLOR, self)
        picker.picked.connect(self._on_color_picked)
        picker.adjustSize()
        picker.move(self.color.mapToGlobal(self.color.rect().bottomLeft() + QPoint(0, 6)))
        picker.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        picker.show()
        picker.shades.setFocus()

    def _on_color_picked(self, color: str) -> None:
        self._color = color
        self._show_color()
        if not self._repaint.isActive():
            self._repaint.start()

    def _show_color(self) -> None:
        swatch = QPixmap(54, 54)
        swatch.fill(QColor(0, 0, 0, 0))
        painter = QPainter(swatch)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(128, 128, 128), 3))
        painter.setBrush(QColor(self._color))
        painter.drawEllipse(3, 3, 48, 48)
        painter.end()
        self.color.setIcon(QIcon(swatch))
        self.color.setText(f" {self._color.upper()}")

    def showEvent(self, event) -> None:
        super().showEvent(event)
        note = self._about_cookies  # a form gives wrapped text less height than it needs
        note.setMinimumHeight(note.heightForWidth(note.width()))
        paint_title_bar(self)

    def done(self, result: int) -> None:
        self._repaint.stop()
        self.color_changed.emit(self._settings.color)
        super().done(result)

    @staticmethod
    def _note() -> QWidget:
        note = label(
            "For videos your account can access, or when YouTube asks for verification. Heavy use "
            "with a signed-in account can get it suspended. On Windows, Firefox is the reliable "
            "choice.",
            "muted",
        )
        note.setWordWrap(True)
        return note

    def accept(self) -> None:
        self._settings.color = self._color
        self._settings.parallel_downloads = self.parallel.value()
        self._settings.rate_limit_kib = self.rate.value()
        self._settings.split_downloads = self.split.isChecked()
        self._settings.detailed_names = self.detailed_names.isChecked()
        self._settings.notify = self.notify.isChecked()
        self._settings.detect_links = self.detect_links.isChecked()
        self._settings.subtitle_languages = self.languages.text().strip()
        self._settings.auto_subtitles = self.auto_subtitles.isChecked()
        self._settings.cookies_browser = self.browser.currentData()
        self._settings.cookies_file = self.cookies.text().strip()
        self._settings.nightly_engine = self.nightly.isChecked()
        super().accept()

    def _update(self) -> None:
        self.accept()
        self.update_requested.emit()

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Cookies file", "", "Cookies (*.txt)")
        if path:
            self.cookies.setText(path)


def _on_the_left(button: QPushButton) -> QHBoxLayout:
    """Keep the button as wide as its text."""
    row = QHBoxLayout()
    row.addWidget(button)
    row.addStretch()
    return row
