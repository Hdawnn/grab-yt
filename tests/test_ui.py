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
    # pytest-qt closes the window, so the confirmation has to answer itself.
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


def wait_done(qtbot, window, count=1):
    jobs = window.queue.jobs
    qtbot.waitUntil(
        lambda: len(jobs) == count and all(j.state is State.DONE for j in jobs), timeout=8000
    )


def watch(video_id):
    return f"https://www.youtube.com/watch?v={video_id}"


def test_pasted_video_is_looked_up_then_downloaded(qtbot, window):
    window._receive(watch("prefetched0"))
    assert window._prefetch.running  # started before any click
    qtbot.waitUntil(lambda: window.notice.text().startswith("Ready"), timeout=5000)
    assert window.notice.text() == "Ready: Clip <b>é</b>  ·  1:01"
    assert window.notice.textFormat() == Qt.TextFormat.PlainText
    window.download_button.click()
    assert window.url.text() == ""
    wait_done(qtbot, window)
    assert "reused lookup" in window.queue.jobs[0].log
    assert [p.name for p in Path(window.settings.destination).iterdir()] == ["prefetched0.mp4"]
    window.clear.click()
    assert not window.queue.jobs


def test_download_waits_for_running_lookup(qtbot, window):
    window._receive(watch("lookupslow0"))
    window.download_button.click()
    download = window.queue.jobs[0]
    assert (download.state, download._process) == (State.RUNNING, None)
    wait_done(qtbot, window)
    assert "reused lookup" in download.log


def test_cancel_while_waiting_for_lookup(qtbot, window):
    window._receive(watch("lookupslow0"))
    window.download_button.click()
    download = window.queue.jobs[0]
    download.cancel()
    assert download.state is State.CANCELLED
    window.queue.retry(download)
    wait_done(qtbot, window)
    assert "own extraction" in download.log


def test_enter_downloads_without_any_lookup(qtbot, window):
    window.url.setText(watch("direct00000"))
    qtbot.keyClick(window.url, Qt.Key.Key_Return)
    assert window._prefetch is None
    wait_done(qtbot, window)
    download = window.queue.jobs[0]
    assert "own extraction" in download.log
    assert window._rows[download].title.full_text() == "Real title"


def test_expired_lookup_falls_back_to_the_url(qtbot, window):
    window._receive(watch("expired0000"))
    qtbot.waitUntil(lambda: not window._prefetch.running, timeout=5000)
    window.submit()
    wait_done(qtbot, window)
    download = window.queue.jobs[0]
    assert "own extraction" in download.log
    assert not download.message


def test_failed_lookup_is_silent_until_download(qtbot, window):
    window._receive(watch("fail0000000"))
    qtbot.waitUntil(lambda: not window._prefetch.running, timeout=5000)
    assert window.notice.text() == ""
    window.submit()
    failing = window.queue.jobs[0]
    qtbot.waitUntil(lambda: failing.state is State.FAILED, timeout=5000)
    assert "Private" in failing.message


def test_changing_the_link_replaces_the_lookup(qtbot, window):
    window._receive(watch("lookupslow0"))
    first = window._prefetch
    window._receive(watch("prefetched0"))
    assert not first.running
    assert window._prefetch.url == watch("prefetched0")
    window._receive("some words")
    assert window._prefetch is None


def test_playlist_selection(qtbot, window):
    window.url.setText("https://x.test/playlist")
    window.submit()
    qtbot.waitUntil(window.collection.isVisible, timeout=5000)
    window.collection.list.item(1).setCheckState(Qt.CheckState.Unchecked)
    assert window.collection.download.text() == "Download 2"
    window.collection.download.click()
    assert not window.collection.isVisible()
    jobs = window.queue.jobs
    folder = "My_ playlist"
    assert [(j.index, j.destination.name) for j in jobs] == [(1, folder), (3, folder)]
    wait_done(qtbot, window, 2)


def test_video_from_playlist_offers_the_rest(qtbot, window):
    window.url.setText(watch("direct00000") + "&list=PL1")
    window.submit()
    assert len(window.queue.jobs) == 1
    window.notice_button.click()
    qtbot.waitUntil(window.collection.isVisible, timeout=5000)
    assert window.collection.list.count() == 3


def test_channel_shows_latest_videos_first(qtbot, window):
    window.url.setText("https://www.youtube.com/@name")
    window.submit()
    qtbot.waitUntil(window.collection.isVisible, timeout=5000)
    assert window.collection.list.count() == 100
    assert "latest 100" in window.collection.title.full_text()
    window.collection.load_all.click()
    qtbot.waitUntil(lambda: window.collection.list.count() == 130, timeout=5000)
    assert not window.collection.load_all.isVisible()


def test_single_video_from_another_site_downloads_directly(qtbot, window):
    window.url.setText("https://x.test/ok")
    window.submit()
    wait_done(qtbot, window)
    assert "reused lookup" in window.queue.jobs[0].log


def test_listing_error_is_explained(qtbot, window):
    window.url.setText("https://x.test/fail")
    window.submit()
    qtbot.waitUntil(lambda: "Private" in window.notice.text(), timeout=5000)
    assert not window.notice_button.isVisible()


def test_failure_then_removal(qtbot, window):
    failing = job(window, "fail")
    window.queue.add(failing)
    qtbot.waitUntil(lambda: failing.state is State.FAILED, timeout=5000)
    assert "Private" in failing.message
    assert "Private video" in failing.log
    window.queue.remove(failing)
    assert not any(Path(window.settings.destination).iterdir())


def test_parallel_limit_cancel_and_resume(qtbot, window):
    jobs = [job(window, f"slow{i}") for i in range(3)]
    for item in jobs:
        assert window.queue.add(item)
    assert not window.queue.add(job(window, "slow0"))  # duplicate
    states = lambda: [j.state for j in jobs]  # noqa: E731
    assert states() == [State.RUNNING, State.RUNNING, State.QUEUED]
    qtbot.waitUntil(lambda: jobs[0].tracker.fraction > 0, timeout=5000)

    jobs[0].cancel()
    qtbot.waitUntil(lambda: jobs[2].state is State.RUNNING, timeout=5000)
    assert jobs[0].state is State.CANCELLED
    assert (jobs[0]._temp_dir / "track.part").exists()  # kept for resuming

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


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX process groups")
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
    (tmp_path / "file").write_text("")
    broken = Job(Media("https://x.test/ok", "x"), DownloadOptions(), tmp_path / "file" / "sub")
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
