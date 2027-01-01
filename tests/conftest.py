import pytest

from ytdownloader.ui.theme import load_fonts


@pytest.fixture(scope="session")
def qapp(qapp):
    """Texts have the same width as in the app, whatever the fonts of the computer."""
    load_fonts(qapp)
    return qapp
