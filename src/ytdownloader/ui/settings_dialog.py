"""Fenêtre des réglages."""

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
        self.setWindowTitle("Réglages")
        self.setMinimumWidth(520)
        self._settings = settings

        self.parallel = QSpinBox()
        self.parallel.setRange(1, 8)
        self.parallel.setValue(settings.parallel_downloads)
        self.rate = QSpinBox()
        self.rate.setRange(0, 1_000_000)
        self.rate.setSingleStep(500)
        self.rate.setSuffix(" Kio/s")
        self.rate.setSpecialValueText("Illimité")
        self.rate.setValue(settings.rate_limit_kib)
        self.rate.setToolTip("Limite appliquée à chaque téléchargement.")
        self.languages = QLineEdit(settings.subtitle_languages)
        self.languages.setPlaceholderText("fr, en")
        self.auto_subtitles = QCheckBox("Inclure les sous-titres générés automatiquement")
        self.auto_subtitles.setChecked(settings.auto_subtitles)
        self.browser = QComboBox()
        self.browser.addItem("Aucun", "")
        for name in BROWSERS:
            self.browser.addItem(name.capitalize(), name)
        self.browser.setCurrentIndex(max(self.browser.findData(settings.cookies_browser), 0))
        self.cookies = QLineEdit(settings.cookies_file)
        self.cookies.setPlaceholderText("Facultatif, prioritaire sur le navigateur")
        browse = QPushButton("Choisir…")
        browse.clicked.connect(self._browse)
        cookies_row = QHBoxLayout()
        cookies_row.addWidget(self.cookies, 1)
        cookies_row.addWidget(browse)
        self.nightly = QCheckBox("Version quotidienne de yt-dlp (corrige YouTube plus vite)")
        self.nightly.setChecked(settings.nightly_engine)
        update = QPushButton("Mettre à jour les outils")
        update.clicked.connect(self._update)

        form = QFormLayout()
        form.addRow("Téléchargements simultanés", self.parallel)
        form.addRow("Débit maximal", self.rate)
        form.addRow("Langues des sous-titres", self.languages)
        form.addRow("", self.auto_subtitles)
        form.addRow("Cookies du navigateur", self.browser)
        form.addRow("Fichier de cookies", cookies_row)
        form.addRow("", self._note())
        form.addRow("Moteur", self.nightly)
        form.addRow("", update)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        for kind, text in (
            (QDialogButtonBox.StandardButton.Save, "Enregistrer"),
            (QDialogButtonBox.StandardButton.Cancel, "Annuler"),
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
            "Utile pour les vidéos auxquelles ton compte a accès, ou si YouTube demande une "
            "vérification. Un usage intensif avec un compte connecté peut entraîner sa suspension. "
            "Sous Windows, Firefox est le choix fiable.",
            "muted",
        )
        note.setWordWrap(True)
        return note

    def accept(self) -> None:
        self._settings.parallel_downloads = self.parallel.value()
        self._settings.rate_limit_kib = self.rate.value()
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
        path, _ = QFileDialog.getOpenFileName(self, "Fichier de cookies", "", "Cookies (*.txt)")
        if path:
            self.cookies.setText(path)
