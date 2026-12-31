import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from ytdownloader.core.engine import Engine
from ytdownloader.core.media import Media
from ytdownloader.core.options import DownloadOptions, Kind
from ytdownloader.core.settings import Settings
from ytdownloader.ui.downloads import Job, State
from ytdownloader.ui.main_window import MainWindow
from ytdownloader.ui.settings_dialog import SettingsDialog


class FakePaths:
    def base_command(self):
        return [sys.executable, str(Path(__file__).parent / "fake_ytdlp.py")]


class FakeEngine(Engine):
    def missing(self):
        return []

    def update_due(self):
        return False

    def paths(self):
        return FakePaths()


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    # pytest-qt ferme la fenêtre : la confirmation doit répondre toute seule.
    yes = QMessageBox.StandardButton.Yes
    monkeypatch.setattr(QMessageBox, "question", lambda *_: yes)
    settings = Settings(destination=str(tmp_path / "out"), parallel_downloads=2)
    engine = FakeEngine(tmp_path / "tools", tools={})
    window = MainWindow(settings, tmp_path / "settings.json", engine)
    qtbot.addWidget(window)
    window.show()
    return window


def job(window, name, **kwargs):
    return Job(
        Media(f"https://x.test/{name}", name),
        DownloadOptions(),
        Path(window.settings.destination),
        **kwargs,
    )


def analyze(qtbot, window, url, page):
    window.url.setText(url)
    window.analyze()
    qtbot.waitUntil(lambda: window.stack.currentWidget() is page, timeout=5000)


def test_video_from_url_to_file(qtbot, window):
    assert not window.download_button.isEnabled()
    analyze(qtbot, window, "https://x.test/ok", window.card)
    assert window.card.title.text() == "Clip <b>é</b>"
    assert window.card.title.textFormat() == Qt.TextFormat.PlainText
    assert [window.options.quality.itemText(i) for i in range(2)] == [
        "Meilleure disponible",
        "1080p",
    ]
    window.download_button.click()
    download = window.queue.jobs[0]
    qtbot.waitUntil(lambda: download.state is State.DONE, timeout=5000)
    assert [p.name for p in Path(window.settings.destination).iterdir()] == ["ok.mp4"]
    window.clear.click()
    assert not window.queue.jobs


def test_playlist_selection(qtbot, window):
    analyze(qtbot, window, "https://x.test/playlist", window.collection)
    window.collection.list.item(1).setCheckState(Qt.CheckState.Unchecked)
    assert window.download_button.text() == "Télécharger (2)"
    window.download_button.click()
    jobs = window.queue.jobs
    assert [(j.index, j.destination.name) for j in jobs] == [
        (1, "Ma_ playlist"),
        (3, "Ma_ playlist"),
    ]
    qtbot.waitUntil(lambda: all(j.state is State.DONE for j in jobs), timeout=5000)


def test_analysis_error_is_explained(qtbot, window):
    window.url.setText("https://x.test/fail")
    window.analyze()
    qtbot.waitUntil(lambda: "privée" in window.notice.text(), timeout=5000)
    assert window.analyze_button.text() == "Analyser"


def test_failure_then_removal(qtbot, window):
    failing = job(window, "fail")
    window.queue.add(failing)
    qtbot.waitUntil(lambda: failing.state is State.FAILED, timeout=5000)
    assert "privée" in failing.message
    assert "Private video" in failing.log
    window.queue.remove(failing)
    assert not any(Path(window.settings.destination).iterdir())


def test_parallel_limit_cancel_and_resume(qtbot, window):
    jobs = [job(window, f"slow{i}") for i in range(3)]
    for item in jobs:
        assert window.queue.add(item)
    assert not window.queue.add(job(window, "slow0"))  # doublon
    states = lambda: [j.state for j in jobs]  # noqa: E731
    assert states() == [State.RUNNING, State.RUNNING, State.QUEUED]
    qtbot.waitUntil(lambda: jobs[0].tracker.fraction > 0, timeout=5000)

    jobs[0].cancel()
    qtbot.waitUntil(lambda: jobs[2].state is State.RUNNING, timeout=5000)
    assert jobs[0].state is State.CANCELLED
    assert (jobs[0]._temp_dir / "piste.part").exists()  # conservé pour la reprise

    window.queue.cancel_all()
    qtbot.waitUntil(lambda: states() == [State.CANCELLED] * 3, timeout=5000)
    window.queue.retry(jobs[0])
    assert jobs[0].state is State.RUNNING


def test_quitting_leaves_no_partial_file(qtbot, window, monkeypatch):
    running = job(window, "slow")
    window.queue.add(running)
    qtbot.waitUntil(lambda: running.tracker.fraction > 0, timeout=5000)
    with monkeypatch.context() as patch:
        patch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
        assert not window.close()
    assert running.state is State.RUNNING
    assert window.close()
    assert running.state is State.CANCELLED
    assert not any(Path(window.settings.destination).iterdir())


@pytest.mark.skipif(sys.platform == "win32", reason="groupes de processus POSIX")
def test_cancel_kills_child_processes(qtbot, window, tmp_path):
    marker = f"300.{id(window)}"
    script = tmp_path / "parent.py"
    script.write_text(f"import subprocess; subprocess.run(['sleep', '{marker}'])")

    def alive():
        return subprocess.run(["pgrep", "-f", f"sleep {marker}"], capture_output=True).stdout

    target = job(window, "x")
    target.setParent(window)
    target.start([sys.executable, str(script)], window._network())
    qtbot.waitUntil(lambda: bool(alive()), timeout=5000)
    target.cancel()
    qtbot.waitUntil(lambda: not alive(), timeout=5000)


def test_unwritable_destination_fails_cleanly(window, tmp_path):
    (tmp_path / "fichier").write_text("")
    broken = Job(Media("https://x.test/ok", "x"), DownloadOptions(), tmp_path / "fichier" / "sous")
    window.queue.add(broken)
    assert broken.state is State.FAILED


def test_options_are_remembered(window):
    window.options.set_kind(Kind.AUDIO)
    window.options.format.setCurrentIndex(window.options.format.findData("flac"))
    assert not window.options.quality.isEnabled()
    assert not window.options.subtitles.isEnabled()
    window._save_settings()
    saved = Settings.load(window._settings_path)
    assert (saved.kind, saved.audio_format, saved.video_format) == ("audio", "flac", "mp4")


def test_settings_dialog(qtbot, window):
    dialog = SettingsDialog(window.settings, window)
    dialog.browser.setCurrentIndex(dialog.browser.findData("firefox"))
    dialog.rate.setValue(1000)
    dialog.accept()
    assert "--cookies-from-browser" in window._network().args()
    assert "1000K" in window._network().args()
