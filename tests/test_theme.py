import itertools

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QFontInfo, QMouseEvent, QPalette
from PySide6.QtWidgets import QApplication, QDialog

from ytdownloader.core.settings import DEFAULT_COLOR, Settings
from ytdownloader.ui.color_picker import ColorPicker
from ytdownloader.ui.settings_dialog import SettingsDialog
from ytdownloader.ui.theme import apply_theme, contrast, derive, is_dark, load_fonts

GREEN = "#1d3a31"


def window_color() -> str:
    return QApplication.palette().color(QPalette.ColorRole.Window).name()


def test_texts_are_readable_on_any_color():
    steps = range(0, 256, 15)
    for window in (QColor(*rgb).name() for rgb in itertools.product(steps, repeat=3)):
        colors = derive(window)
        assert colors["window"] == window
        pairs = [(ink, back) for ink in ("text", "muted") for back in ("window", "field")]
        for ink, back in [*pairs, ("danger", "window"), ("window", "text_hover")]:
            assert contrast(colors[ink], colors[back]) >= 4.5, (window, ink, back)


def test_default_is_dark():
    assert is_dark(DEFAULT_COLOR)
    assert Settings().color == DEFAULT_COLOR
    assert not is_dark("#f2d14b")


def test_bundled_font_is_used(qapp):
    font = qapp.font()
    load_fonts(qapp)
    used = QFontInfo(qapp.font())
    qapp.setFont(font)
    assert used.family() == "Inter Display"


@pytest.fixture
def picker(qtbot):
    picker = ColorPicker(GREEN, DEFAULT_COLOR)
    qtbot.addWidget(picker)
    picker.show()
    return picker


def drag(pad, x: int, y: int) -> None:
    """Move the mouse with its button down, which qtbot.mouseMove does not do."""
    left, position = Qt.MouseButton.LeftButton, QPointF(x, y)
    kind, none = QEvent.Type.MouseMove, Qt.KeyboardModifier.NoModifier
    event = QMouseEvent(kind, position, pad.mapToGlobal(position), left, left, none)
    QApplication.sendEvent(pad, event)


def test_color_follows_the_mouse(qtbot, picker):
    seen = []
    picker.picked.connect(seen.append)
    left = Qt.MouseButton.LeftButton
    shades, hues = picker.shades, picker.hues
    qtbot.mousePress(shades, left, pos=QPoint(shades.width() // 2, shades.height() // 2))
    drag(shades, 0, 0)
    assert picker.color() == "#ffffff"
    drag(shades, 5000, -50)  # beyond the edge
    assert QColor(picker.color()).getHsv()[1:3] == (255, 255)
    qtbot.mouseRelease(shades, left)
    qtbot.mouseClick(hues, left, pos=QPoint(hues.width() * 2 // 3, 5))
    assert picker.color() == "#0000ff"
    assert len(seen) == 4
    assert seen[-1] == picker.color()
    assert picker.code.text() == "#0000FF"


def test_hue_bar_acts_on_black(qtbot, picker):
    picker.reset.click()
    assert picker.color() == DEFAULT_COLOR
    qtbot.mouseClick(picker.hues, Qt.MouseButton.LeftButton, pos=QPoint(100, 5))
    color = QColor(picker.color())
    assert color.green() > color.red() > 0 or color.green() > color.blue()
    assert is_dark(picker.color())


def test_gray_keeps_the_hue(picker):
    hue = picker.hues.x
    picker.shades.moved.emit(0, 0.5)
    assert picker.hues.x == pytest.approx(hue, abs=0.01)


def test_arrow_keys_and_typed_code(qtbot, picker):
    before = picker.shades.x
    qtbot.keyClick(picker.shades, Qt.Key.Key_Right)
    assert picker.shades.x == pytest.approx(before + 0.01)
    picker.code.clear()
    qtbot.keyClicks(picker.code, "#3b14")
    assert picker.color() != "#3b1420"
    qtbot.keyClicks(picker.code, "20")
    assert picker.color() == "#3b1420"


@pytest.mark.parametrize("saved", [True, False])
def test_color_is_shown_at_once_then_kept_or_put_back(qtbot, saved):
    settings = Settings()
    dialog = SettingsDialog(settings)
    qtbot.addWidget(dialog)
    dialog.color_changed.connect(lambda color: apply_theme(dialog, color))
    dialog.show()
    dialog.color.click()
    picker = dialog.findChild(ColorPicker)
    for color in ("#402020", "#204020", GREEN):
        picker.code.setText(color)
        picker.code.textEdited.emit(color)
    qtbot.waitUntil(lambda: window_color() == GREEN, timeout=2000)
    assert settings.color == DEFAULT_COLOR
    picker.close()
    dialog.done(QDialog.DialogCode.Rejected) if not saved else dialog.accept()
    assert settings.color == window_color() == (GREEN if saved else DEFAULT_COLOR)
