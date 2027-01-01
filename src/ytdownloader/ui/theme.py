"""Appearance: black and white, light or dark like the system."""

from __future__ import annotations

from pathlib import Path
from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

_ASSETS = Path(__file__).parent.parent / "assets"
_LIGHT = {
    "window": "#f4f4f5",
    "surface": "#ffffff",
    "border": "#d4d4d8",
    "placeholder": "#e7e7ea",
    "text": "#0a0a0b",
    "muted": "#5c5c64",
    "accent": "#0a0a0b",
    "accent_hover": "#34343a",
    "on_accent": "#ffffff",
    "danger": "#b3261e",
}
_DARK = {
    "window": "#0a0a0b",
    "surface": "#17171a",
    "border": "#36363c",
    "placeholder": "#26262b",
    "text": "#f4f4f5",
    "muted": "#a1a1aa",
    "accent": "#f4f4f5",
    "accent_hover": "#cfcfd4",
    "on_accent": "#0a0a0b",
    "danger": "#ff8a80",
}
_STYLE = Template("""
QFrame#card { background: $surface; border: 1px solid $border; border-radius: 6px; }
QLabel#title { font-size: 15px; font-weight: 600; }
QLabel#video { font-size: 16px; font-weight: 700; }
QLabel#heading { font-size: 14px; font-weight: 600; }
QLabel#muted { color: $muted; }
QLabel#error { color: $danger; }
QLineEdit { padding: 3px 5px; border: 1px solid $border; border-radius: 4px;
  background: $surface; }
QLineEdit:focus { border-color: $accent; }
QSpinBox QLineEdit { padding: 0; border: none; }
QLineEdit#url { padding: 8px 10px; font-size: 14px; border: 1px solid $border;
  border-radius: 5px; background: $surface; }
QLineEdit#url:focus { border: 2px solid $accent; padding: 7px 9px; }
QComboBox { padding: 4px 8px; border: 1px solid $border; border-radius: 5px;
  background: $surface; color: $text; }
QComboBox:hover, QComboBox:focus { border-color: $accent; }
QComboBox:disabled { color: $muted; background: $window; border-color: $border; }
QComboBox::drop-down { width: 24px; border: none; }
QComboBox::down-arrow { width: 11px; height: 11px; image: url("$arrow"); }
QComboBox QAbstractItemView { border: 1px solid $border; background: $surface; outline: none; }
QScrollBar:vertical { width: 10px; background: transparent; }
QScrollBar::handle:vertical { min-height: 32px; margin: 0 1px; border-radius: 4px;
  background: $border; }
QScrollBar::handle:vertical:hover { background: $muted; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QPushButton { padding: 6px 12px; border: 1px solid $border; border-radius: 5px;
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
QCheckBox::indicator:checked, QListWidget::indicator:checked { width: 13px; height: 13px;
  border: 1px solid $accent; border-radius: 3px; background: $accent; image: url("$check"); }
QListWidget { border: none; background: $surface; outline: none; }
QListWidget::item { padding: 4px 2px; border-radius: 5px; color: $text; }
QListWidget::item:hover, QListWidget::item:focus { background: $window; color: $text; }
""")


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    hints = app.styleHints()

    def refresh() -> None:
        dark = hints.colorScheme() == Qt.ColorScheme.Dark
        colors = _DARK if dark else _LIGHT
        app.setPalette(_palette(colors))
        # The check mark is drawn on the accent, hence the opposite shade.
        check, arrow = ("dark", "light") if dark else ("light", "dark")
        app.setStyleSheet(
            _STYLE.substitute(
                colors,
                check=(_ASSETS / f"check-{check}.png").as_posix(),
                arrow=(_ASSETS / f"arrow-{arrow}.png").as_posix(),
            )
        )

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
        (role.Mid, "placeholder"),
    ):
        palette.setColor(target, QColor(colors[name]))
    for target in (role.WindowText, role.Text, role.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, target, QColor(colors["muted"]))
    return palette
