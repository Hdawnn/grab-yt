"""Settings dialog."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QIcon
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
from ..core.settings import BROWSERS, Settings
from .widgets import label


class SettingsDialog(QDialog):
    update_requested = Signal()

    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(520)
        self._settings = settings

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
        cookies_row.addWidget(self.cookies, 1)
        cookies_row.addWidget(browse)
        self.nightly = QCheckBox("Daily yt-dlp builds (faster YouTube fixes)")
        self.nightly.setChecked(settings.nightly_engine)
        update = QPushButton("Update tools")
        update.clicked.connect(self._update)

        form = QFormLayout()
        form.addRow("Parallel downloads", self.parallel)
        form.addRow("Speed limit", self.rate)
        form.addRow("", self.detailed_names)
        form.addRow("", self.notify)
        form.addRow("", self.detect_links)
        form.addRow("Subtitle languages", self.languages)
        form.addRow("", self.auto_subtitles)
        form.addRow("Browser cookies", self.browser)
        form.addRow("Cookies file", cookies_row)
        form.addRow("", self._note())
        form.addRow("Engine", self.nightly)
        form.addRow("", update)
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
        layout.addLayout(form)
        layout.addWidget(label(f"Version {__version__}", "muted"))
        layout.addWidget(buttons)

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
        self._settings.parallel_downloads = self.parallel.value()
        self._settings.rate_limit_kib = self.rate.value()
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
