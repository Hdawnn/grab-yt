"""Apparence : palette claire ou sombre, selon le système."""

from __future__ import annotations

from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

_LIGHT = {
    "window": "#f3f5f4",
    "surface": "#ffffff",
    "border": "#d5dbd8",
    "text": "#18211e",
    "muted": "#5a6762",
    "accent": "#0b7a5e",
    "accent_hover": "#096a51",
    "on_accent": "#ffffff",
    "danger": "#b3261e",
}
_DARK = {
    "window": "#141917",
    "surface": "#1d2421",
    "border": "#35403b",
    "text": "#e7edea",
    "muted": "#9daba5",
    "accent": "#3ecf9f",
    "accent_hover": "#5bdab0",
    "on_accent": "#06241a",
    "danger": "#ff8a80",
}
_STYLE = Template("""
QFrame#card { background: $surface; border: 1px solid $border; border-radius: 10px; }
QLabel#title { font-size: 15px; font-weight: 600; }
QLabel#heading { font-size: 14px; font-weight: 600; }
QLabel#muted { color: $muted; }
QLabel#error { color: $danger; }
QLabel#thumb { background: $window; border-radius: 6px; }
QLineEdit#url { padding: 8px 10px; font-size: 14px; border: 1px solid $border;
  border-radius: 8px; background: $surface; }
QLineEdit#url:focus { border: 2px solid $accent; padding: 7px 9px; }
QPushButton { padding: 6px 12px; border: 1px solid $border; border-radius: 7px;
  background: $surface; color: $text; }
QPushButton:hover, QPushButton:focus { border-color: $accent; }
QPushButton:disabled { color: $muted; background: $window; border-color: $border; }
QPushButton:checked { background: $accent; color: $on_accent; border-color: $accent; }
QPushButton#primary { background: $accent; color: $on_accent; border-color: $accent;
  font-weight: 600; padding: 8px 18px; }
QPushButton#primary:hover, QPushButton#primary:focus { background: $accent_hover; }
QPushButton#primary:disabled { background: $border; color: $muted; border-color: $border; }
QProgressBar { border: none; border-radius: 3px; background: $border; max-height: 6px; }
QProgressBar::chunk { border-radius: 3px; background: $accent; }
QScrollArea, QWidget#plain { background: transparent; border: none; }
QCheckBox::indicator:unchecked, QListWidget::indicator:unchecked { width: 13px; height: 13px;
  border: 1px solid $muted; border-radius: 3px; background: $surface; }
QListWidget { border: 1px solid $border; border-radius: 8px; background: $surface; }
""")


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    hints = app.styleHints()

    def refresh() -> None:
        dark = hints.colorScheme() == Qt.ColorScheme.Dark
        colors = _DARK if dark else _LIGHT
        app.setPalette(_palette(colors))
        app.setStyleSheet(_STYLE.substitute(colors))

    hints.colorSchemeChanged.connect(refresh)
    refresh()


def _palette(colors: dict[str, str]) -> QPalette:
    role = QPalette.ColorRole
    palette = QPalette()
    for target, name in (
        (role.Window, "window"),
        (role.Base, "surface"),
        (role.AlternateBase, "window"),
        (role.Button, "surface"),
        (role.WindowText, "text"),
        (role.Text, "text"),
        (role.ButtonText, "text"),
        (role.ToolTipBase, "surface"),
        (role.ToolTipText, "text"),
        (role.PlaceholderText, "muted"),
        (role.Highlight, "accent"),
        (role.HighlightedText, "on_accent"),
        (role.Link, "accent"),
    ):
        palette.setColor(target, QColor(colors[name]))
    for target in (role.WindowText, role.Text, role.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, target, QColor(colors["muted"]))
    return palette
