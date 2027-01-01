"""Appearance: everything is derived from the color chosen for the window."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path
from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication, QWidget

_ASSETS = Path(__file__).parent.parent / "assets"
SCROLL_BAR = 10  # width
_READABLE = 4.5  # contrast required by WCAG AA
_STYLE = Template("""
QLabel#title, QLabel#video, QLabel#section { font-size: 17px; font-weight: 600;
  letter-spacing: 0px; }
QLabel#heading { font-size: 15px; font-weight: 600; }
QLabel#status, QLabel#detail, QLabel#error { font-size: 13px; }
QLabel#muted, QLabel#detail { color: $muted; }
QLabel#error { color: $danger; }
QFrame#row { border: none; border-top: 1px solid $line; }
QToolTip { padding: 4px 6px; border: 1px solid $line; background: $field; color: $text; }

QLineEdit, QComboBox { padding: 5px 10px; border: 1px solid $field; border-radius: 4px;
  background: $field; color: $text; }
QLineEdit:focus, QComboBox:hover, QComboBox:focus { border-color: $muted; }
QLineEdit:disabled, QComboBox:disabled { color: $muted; }
QLineEdit#url { padding: 0 12px; min-height: 40px; font-size: 15px; }
QLineEdit { placeholder-text-color: $muted; }
QSpinBox { padding: 5px 10px; min-height: 22px; border: 1px solid $field; border-radius: 4px;
  background: $field; color: $text; }
QSpinBox:focus { border-color: $muted; }
QSpinBox QLineEdit { padding: 0; border: none; }
QSpinBox::up-button, QSpinBox::down-button { width: 28px; border: none; background: none; }
QSpinBox::up-arrow { width: 9px; height: 9px; image: url("$up"); }
QSpinBox::down-arrow { width: 9px; height: 9px; image: url("$arrow"); }
QComboBox { min-height: 22px; }
QComboBox::drop-down { width: 28px; border: none; }
QComboBox::down-arrow { width: 11px; height: 11px; image: url("$arrow"); }
QComboBox QAbstractItemView { border: 1px solid $line; background: $field; color: $text;
  outline: none; }

QPushButton { padding: 6px 14px; border: 1px solid $field; border-radius: 4px;
  background: $field; color: $text; }
QPushButton:hover, QPushButton:focus { border-color: $muted; }
QPushButton:disabled { color: $muted; }
QDialogButtonBox QPushButton:default { background: $text; color: $window; border-color: $text;
  font-weight: 600; }
QPushButton#primary { padding: 0 25px; min-height: 40px; font-size: 15px; font-weight: 600;
  background: $text; color: $window; border-color: $text; }
QPushButton#primary:hover, QPushButton#primary:focus { background: $text_hover; }
QPushButton#primary:disabled { background: $line; color: $muted; border-color: $line; }
QPushButton#flat, QPushButton#quiet { padding: 7px 0 7px 20px; border: none;
  background: transparent; }
QPushButton#flat { font-weight: 500; }
QPushButton#quiet { color: $muted; }
QPushButton#flat:hover, QPushButton#flat:focus, QPushButton#quiet:focus {
  text-decoration: underline; }
QPushButton#quiet:hover, QPushButton#quiet:focus { color: $text; }
QPushButton#flat:disabled { color: $muted; }
QPushButton#tab { padding: 0 0 4px 0; border: none; border-bottom: 2px solid transparent;
  border-radius: 0; background: transparent; color: $muted; font-size: 16px; }
QPushButton#tab:hover, QPushButton#tab:focus { color: $text; }
QPushButton#tab:focus { border-bottom-color: $muted; }
QPushButton#tab:checked { color: $text; font-weight: 600; border-bottom-color: $text; }

QProgressBar { border: none; border-radius: 0; background: $line; max-height: 3px; }
QProgressBar::chunk { background: $text; }
QCheckBox { spacing: 8px; }
QCheckBox:disabled { color: $muted; }
QCheckBox::indicator, QListWidget::indicator { width: 14px; height: 14px;
  border: 1px solid $muted; border-radius: 4px; }
QCheckBox::indicator:hover, QCheckBox::indicator:focus { border-color: $text; }
QCheckBox::indicator:checked, QListWidget::indicator:checked { border-color: $text;
  background: $text; image: url("$check"); }
QScrollArea, QWidget#plain { border: none; background: transparent; }
QListWidget { border: none; background: $window; outline: none; }
QListWidget::item { padding: 4px 2px; border-radius: 4px; color: $text; }
QListWidget::item:hover, QListWidget::item:focus { background: $field; color: $text; }
QScrollBar:vertical { width: ${scroll_bar}px; background: transparent; }
QScrollBar::handle:vertical { min-height: 32px; margin: 0 2px; border-radius: 3px;
  background: $line; }
QScrollBar::handle:vertical:hover { background: $muted; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QFrame#popup { border: 1px solid $line; background: $window; }
""")


def load_fonts(app: QApplication) -> None:
    """The same letters on every computer; other scripts use the fonts of the system."""
    for path in sorted((_ASSETS / "fonts").glob("*.otf")):
        QFontDatabase.addApplicationFont(str(path))
    font = QFont("Inter Display")
    font.setPixelSize(14)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.15)  # drawn for larger sizes
    app.setFont(font)


def apply_theme(window: QWidget, color: str) -> None:
    """Color this window and the dialogs it opens.

    Styling the whole application would be several times slower with a long queue, too slow to
    follow the mouse in the color picker.
    """
    app = QApplication.instance()
    colors = derive(color)
    light_text = is_dark(color)
    if app.style().name() != "fusion":  # setting it again would redraw everything once more
        app.setStyle("Fusion")
    # For what the system draws, such as the title bar.
    scheme = Qt.ColorScheme.Dark if light_text else Qt.ColorScheme.Light
    if app.styleHints().colorScheme() != scheme:
        app.styleHints().setColorScheme(scheme)
    app.setPalette(_palette(colors))
    # The check mark is drawn on the color of the text, hence the opposite shade.
    check, arrow = ("dark", "light") if light_text else ("light", "dark")
    window.setStyleSheet(
        _STYLE.substitute(
            colors,
            scroll_bar=SCROLL_BAR,
            check=(_ASSETS / f"check-{check}.png").as_posix(),
            arrow=(_ASSETS / f"arrow-{arrow}.png").as_posix(),
            up=(_ASSETS / f"up-{arrow}.png").as_posix(),
        )
    )
    for shown in app.topLevelWidgets():
        if shown.isVisible():
            paint_title_bar(shown)


def paint_title_bar(window: QWidget) -> bool:
    """Give the title bar the color of the window (Windows 11; others keep theirs)."""
    if sys.platform != "win32" or QApplication.platformName() != "windows":
        return False
    color = window.palette().color(QPalette.ColorRole.Window)
    value = ctypes.c_int(color.red() | color.green() << 8 | color.blue() << 16)
    handle = ctypes.c_void_p(int(window.winId()))
    caption = 35  # DWMWA_CAPTION_COLOR
    return not ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, caption, ctypes.byref(value), 4)


# --- Colors ---------------------------------------------------------------------------------


def is_dark(color: str) -> bool:
    """Whether white is easier to read than black on this color."""
    return contrast(color, "#ffffff") >= contrast(color, "#000000")


def derive(window: str) -> dict[str, str]:
    """Every color of the interface; the texts stay readable whatever the window's."""
    ink, paper = ("#ffffff", "#000000") if is_dark(window) else ("#000000", "#ffffff")
    text = _blend(window, ink, 0.94, 7, window)
    field = mix(window, text, 0.08)
    if contrast(field, text) < 6:  # a mid-tone: fields go the other way, to stay readable
        field = mix(window, paper, 0.12)
    hover = mix(text, window, 0.12)
    danger = "#ff8a80" if ink == "#ffffff" else "#b3261e"
    return {
        "window": QColor(window).name(),
        "field": field,
        "line": mix(window, text, 0.16),
        "text": text,
        "text_hover": hover if contrast(hover, window) >= _READABLE else text,
        "muted": _blend(window, text, 0.64, _READABLE, window, field),
        "danger": next(
            shade
            for step in range(11)
            if contrast(shade := mix(danger, text, step / 10), window) >= _READABLE or step == 10
        ),
    }


def _blend(start: str, end: str, share: float, target: float, *behind: str) -> str:
    """Blend two colors, going further if the contrast with what is behind requires it."""
    while share < 1:
        color = mix(start, end, share)
        if min(contrast(color, other) for other in behind) >= target:
            return color
        share += 0.02
    return end


def mix(first: str, second: str, share: float) -> str:
    a, b = QColor(first).getRgb()[:3], QColor(second).getRgb()[:3]
    return QColor(*(round(x + (y - x) * share) for x, y in zip(a, b, strict=True))).name()


def contrast(first: str, second: str) -> float:
    low, high = sorted((_luminance(first), _luminance(second)))
    return (high + 0.05) / (low + 0.05)


def _luminance(color: str) -> float:
    linear = (
        part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4
        for part in QColor(color).getRgbF()[:3]
    )
    return sum(weight * part for weight, part in zip((0.2126, 0.7152, 0.0722), linear, strict=True))


def _palette(colors: dict[str, str]) -> QPalette:
    role = QPalette.ColorRole
    palette = QPalette()
    for target, name in (
        (role.Window, "window"),
        (role.Base, "field"),
        (role.AlternateBase, "window"),
        (role.Button, "field"),
        (role.WindowText, "text"),
        (role.Text, "text"),
        (role.ButtonText, "text"),
        (role.ToolTipBase, "field"),
        (role.ToolTipText, "text"),
        (role.PlaceholderText, "muted"),
        (role.Highlight, "text"),
        (role.HighlightedText, "window"),
        (role.Link, "text"),
        (role.Mid, "field"),
    ):
        palette.setColor(target, QColor(colors[name]))
    for target in (role.WindowText, role.Text, role.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, target, QColor(colors["muted"]))
    return palette
