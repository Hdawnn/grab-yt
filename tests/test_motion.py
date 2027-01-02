import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QScrollArea, QWidget

from ytdownloader.ui import motion
from ytdownloader.ui.motion import Motion, WheelGlide, wanted


def test_the_setting_of_the_system_can_be_read():
    assert wanted() in (True, False)


@pytest.mark.parametrize("animated", [True, False])
def test_motion_always_ends_on_its_target(qtbot, qapp, monkeypatch, animated):
    monkeypatch.setattr(motion, "wanted", lambda: animated)
    values, ends = [], []
    move = Motion(qapp, values.append, 60)
    move.finished.connect(lambda: ends.append(values[-1]))
    for start, end in ((0, 84), (84, 0), (0.0, 1.0)):
        values.clear()
        move.run(start, end)
        if not animated:
            assert values[-1] == end
        qtbot.waitUntil(lambda: not move.running, timeout=1000)
        assert values[-1] == ends.pop() == end
        assert not ends


def test_motion_can_change_its_mind(qtbot, qapp):
    values = []
    move = Motion(qapp, values.append, 60)
    move.run(0, 100)
    move.run(20, 50)
    qtbot.waitUntil(lambda: not move.running, timeout=1000)
    assert values[-1] == 50


@pytest.fixture
def area(qtbot):
    area = QScrollArea()
    qtbot.addWidget(area)
    content = QWidget()
    content.setFixedSize(100, 2000)
    area.setWidget(content)
    area.resize(200, 200)
    WheelGlide(area)
    area.show()
    return area


def turn(area, angle, pixels=0):
    place = QPointF(20, 20)
    event = QWheelEvent(
        place,
        area.viewport().mapToGlobal(place),
        QPoint(0, pixels),
        QPoint(0, angle),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(area.viewport(), event)
    return area.verticalScrollBar().value()


def test_wheel_glides_as_far_as_usual(area, qtbot):
    bar = area.verticalScrollBar()
    step = bar.singleStep() * QApplication.wheelScrollLines()
    assert turn(area, -120) < step
    turn(area, -120)  # before the first one ends: both count
    qtbot.waitUntil(lambda: bar.value() == 2 * step, timeout=1000)
    for _ in range(3):
        turn(area, 120)
    qtbot.waitUntil(lambda: bar.value() == 0, timeout=1000)


def test_touchpad_is_followed_at_once(area):
    assert turn(area, -30, pixels=-30) > 0
