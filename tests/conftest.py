import pytest

from ytdownloader.ui import motion
from ytdownloader.ui.theme import load_fonts


@pytest.fixture(scope="session")
def qapp(qapp):
    """Texts have the same width as in the app, whatever the fonts of the computer."""
    load_fonts(qapp)
    return qapp


@pytest.fixture(autouse=True)
def animated(monkeypatch):
    """Whatever the settings of this computer: Windows servers have animations turned off."""
    monkeypatch.setattr(motion, "wanted", lambda: True)
