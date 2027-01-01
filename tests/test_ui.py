import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QBuffer, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QMessageBox

from ytdownloader.core.engine import Engine
from ytdownloader.core.media import Collection, Media
from ytdownloader.core.options import DownloadOptions, Kind
from ytdownloader.core.settings import Settings
from ytdownloader.core.store import load_queue
from ytdownloader.ui import thumbnails
from ytdownloader.ui.background import EngineInstaller
from ytdownloader.ui.downloads import Job, State
from ytdownloader.ui.main_window import MainWindow
from ytdownloader.ui.notifier import Notifier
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


def picture(color="red", width=320, height=180):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    return image


@pytest.fixture
def fetched(monkeypatch):
    """The thumbnails that were requested, without touching the network."""
    urls = []

    def fetch(url):
        urls.append(url)
        return QImage() if "missing" in url else picture()

    monkeypatch.setattr(thumbnails, "fetch", fetch)
    return urls


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch, fetched):
    # pytest-qt closes the window, so the confirmation has to answer itself.
    yes = QMessageBox.StandardButton.Yes
    monkeypatch.setattr(QMessageBox, "question", lambda *_: yes)
    settings = Settings(destination=str(tmp_path / "out"), parallel_downloads=2)
    engine = FakeEngine(tmp_path / "tools", tools={})
    # Never touch the real desktop, and keep what would have been shown.
    monkeypatch.setattr(Notifier, "show", lambda self, *message: messages.append(message))
    messages.clear()
    window = MainWindow(settings, tmp_path / "settings.json", engine)
    qtbot.addWidget(window)
    window.show()
    return window


messages: list[tuple[str, str]] = []


@pytest.fixture
def reopen(qtbot, window):
    """Close the window, then open the app again."""

    def restart():
        window.close()
        again = MainWindow(
            Settings.load(window._settings_path), window._settings_path, window.engine
        )
        qtbot.addWidget(again)
        again.show()
        return again

    return restart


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
    assert window.preview.title.full_text() == "Loading the details…"
    qtbot.waitUntil(lambda: "Clip" in window.preview.title.full_text(), timeout=5000)
    assert window.preview.title.full_text() == "Clip <b>é</b>"
    assert window.preview.title.textFormat() == Qt.TextFormat.PlainText
    assert window.preview.picture._badge == "1:01"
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
    assert (jobs[0]._work_dir / "parts" / "track.part").exists()  # kept for resuming

    window.queue.cancel_all()
    qtbot.waitUntil(lambda: states() == [State.CANCELLED] * 3, timeout=5000)
    window.queue.retry(jobs[0])
    assert jobs[0].state is State.RUNNING


def test_quitting_asks_then_keeps_the_download(qtbot, window, monkeypatch, reopen):
    running = job(window, "slow")
    window.queue.add(running)
    qtbot.waitUntil(lambda: running.tracker.fraction > 0, timeout=5000)
    with monkeypatch.context() as patch:
        patch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
        assert not window.close()
    assert running.state is State.RUNNING
    again = reopen()
    assert running._process is None  # stopped, not left behind
    (resumed,) = again.queue.jobs
    assert (resumed.state, resumed.title) == (State.RUNNING, "Real title")
    assert resumed._work_dir == running._work_dir
    assert (resumed._work_dir / "parts" / "track.part").exists()
    again.queue.cancel_all()
    qtbot.waitUntil(lambda: resumed.state is State.CANCELLED, timeout=5000)
    again.queue.remove(resumed)
    assert not any(Path(window.settings.destination).iterdir())


def test_stopped_downloads_come_back_as_they_were(qtbot, window, reopen):
    failing, cancelled, done = (job(window, name) for name in ("fail", "slow", "ok"))
    window.queue.add(failing, cancelled, done)
    qtbot.waitUntil(lambda: cancelled.tracker.fraction > 0, timeout=5000)
    cancelled.cancel()
    qtbot.waitUntil(lambda: not window.queue.active(), timeout=5000)
    again = reopen()
    states = [(j.state, j.message, j.tracker.fraction) for j in again.queue.jobs]
    assert states == [
        (State.FAILED, failing.message, failing.tracker.fraction),
        (State.CANCELLED, "", cancelled.tracker.fraction),
    ]
    assert messages[-1:] in ([], [("Downloads finished", "1 finished, 1 failed")])


def test_queue_is_saved_while_running(qtbot, window):
    """So that a crash or a power cut loses nothing."""
    window.queue.add(job(window, "slow"))
    qtbot.waitUntil(lambda: len(load_queue(window._queue_path)) == 1, timeout=5000)


def test_restored_queue_waits_for_the_tools(qtbot, window, tmp_path, monkeypatch):
    window.queue.add(job(window, "ok"))
    window.queue.jobs[0].cancel()
    window.queue.retry(window.queue.jobs[0])
    window.close()
    monkeypatch.setattr(FakeEngine, "missing", lambda self: ["yt-dlp"])
    monkeypatch.setattr(EngineInstaller, "start", lambda *_: None)
    again = MainWindow(window.settings, window._settings_path, window.engine)
    qtbot.addWidget(again)
    assert [j.state for j in again.queue.jobs] == [State.QUEUED]
    monkeypatch.setattr(FakeEngine, "missing", lambda self: [])
    again._on_engine_ready(["yt-dlp"])
    wait_done(qtbot, again)


def test_several_links_at_once(qtbot, window):
    playlist = "https://www.youtube.com/playlist?list=PL1"
    links = [watch("prefetched0"), watch("direct00000"), playlist, "https://x.test/ok"]
    window._receive("\n".join(links))
    assert window.notice.text() == "4 links ready to download."
    window.download_button.click()
    assert window.url.text() == playlist  # left there to be opened on its own
    assert "one at a time" in window.notice.text()
    wait_done(qtbot, window, 3)
    names = {p.name for p in Path(window.settings.destination).iterdir()}
    assert names == {"prefetched0.mp4", "direct00000.mp4", "ok.mp4"}


def test_unexpected_list_among_several_links(qtbot, window):
    window._receive("https://x.test/playlist https://x.test/fail")
    window.submit()
    jobs = window.queue.jobs
    qtbot.waitUntil(lambda: all(j.state is State.FAILED for j in jobs), timeout=5000)
    assert "This link is a list" in jobs[0].message
    assert "Private" in jobs[1].message


def test_notice_about_links_goes_away_with_them(window):
    window._receive("https://x.test/1 https://x.test/2")
    assert window.notice.text()
    window._receive("")
    assert not window.notice.text()


def test_same_title_and_repeated_download(qtbot, window):
    window.queue.add(job(window, "same1"), job(window, "same2"))
    wait_done(qtbot, window, 2)
    folder = Path(window.settings.destination)
    assert {p.name for p in folder.iterdir()} == {"same.mp4", "same (2).mp4"}
    window.queue.add(job(window, "same1"))
    repeated = window.queue.jobs[-1]
    assert (repeated.state, repeated.message) == (State.DONE, "Already downloaded")
    assert len(list(folder.iterdir())) == 2


def test_many_jobs_ending_at_once(window, tmp_path):
    (tmp_path / "file").write_text("")
    folder = tmp_path / "file" / "sub"
    jobs = [Job(Media(f"https://x.test/{i}", "x"), DownloadOptions(), folder) for i in range(1500)]
    window._in_bulk(lambda: window.queue.add(*jobs))
    assert all(j.state is State.FAILED for j in jobs)


def test_clip_applies_to_one_video_only(qtbot, window):
    panel = window.options
    panel.format.setCurrentIndex(panel.format.findData("mkv"))
    panel.clip.setChecked(True)
    assert (panel.format.currentData(), panel.format.isEnabled()) == ("mp4", False)
    window._receive(watch("direct00000"))
    window.submit()
    assert "Enter where" in window.notice.text()
    assert window.url.text()
    panel.clip_start.setText("1:20")
    window._receive(f"{watch('direct00000')} {watch('prefetched0')}")
    window.submit()
    assert "one video at a time" in window.notice.text()
    assert not window.queue.jobs
    window._receive(watch("direct00000"))
    window.submit()
    assert window.queue.jobs[0].options.clip == (80, None)
    assert (panel.clip.isChecked(), panel.clip_start.text()) == (False, "")
    assert panel.format.currentData() == "mkv"  # the usual choice is back
    wait_done(qtbot, window)


def test_clip_of_a_whole_playlist_is_refused(qtbot, window):
    window.options.clip.setChecked(True)
    window.options.clip_end.setText("10")
    window.url.setText("https://x.test/playlist")
    window.submit()
    qtbot.waitUntil(window.collection.isVisible, timeout=5000)
    window.collection.download.click()
    assert "one video at a time" in window.notice.text()
    assert window.collection.isVisible()


@pytest.mark.parametrize(("away", "enabled"), [(True, True), (True, False), (False, True)])
def test_notification_only_when_useful(qtbot, window, monkeypatch, away, enabled):
    monkeypatch.setattr(QApplication, "activeWindow", lambda: None if away else window)
    window.settings.notify = enabled
    window.queue.add(job(window, "ok"), job(window, "fail"))
    with qtbot.waitSignal(window.queue.idle, timeout=5000):
        pass
    expected = [("Downloads finished", "1 finished, 1 failed")] if away and enabled else []
    assert messages == expected


def test_notification_names_a_single_download(qtbot, window, monkeypatch):
    monkeypatch.setattr(QApplication, "activeWindow", lambda: None)
    window.queue.add(job(window, "ok"))
    wait_done(qtbot, window)
    assert messages == [("Download finished", "Real title")]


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
    dialog.detailed_names.setChecked(True)
    dialog.notify.setChecked(False)
    dialog.accept()
    assert "--cookies-from-browser" in window._network().args()
    assert "1000K" in window._network().args()
    assert window.options.options().detailed_name
    assert not window.settings.notify


def shown(widget):
    """The colour in the upper part of a widget, away from badges and logos."""
    return widget.grab().toImage().pixelColor(widget.width() // 2, 6).name()


def test_preview_shows_the_picture_before_the_details(qtbot, window, fetched):
    assert shown(window.preview.picture) != "#ff0000"
    window._receive(watch("lookupslow0"))
    qtbot.waitUntil(lambda: shown(window.preview.picture) == "#ff0000", timeout=3000)
    assert window._prefetch.running  # the link alone was enough
    assert fetched == ["https://i.ytimg.com/vi/lookupslow0/mqdefault.jpg"]
    window.url.clear()
    qtbot.waitUntil(lambda: shown(window.preview.picture) != "#ff0000", timeout=3000)


def test_preview_survives_a_failed_lookup(qtbot, window):
    window._receive(watch("failfailfai"))
    qtbot.waitUntil(lambda: "not available" in window.preview.title.full_text(), timeout=5000)
    assert window.notice.text() == ""


def test_finished_download_opens_from_its_picture(qtbot, window, monkeypatch):
    opened = []
    monkeypatch.setattr("ytdownloader.ui.widgets.open_path", opened.append)
    window.queue.add(job(window, "slow"), job(window, "ok"))
    slow, done = (window._rows[j] for j in window.queue.jobs)
    qtbot.waitUntil(lambda: done.job.state is State.DONE, timeout=8000)
    for row in (slow, done):
        qtbot.mouseClick(row.picture, Qt.MouseButton.LeftButton)
    assert [path.name for path in opened] == ["ok.mp4"]
    window.queue.cancel_all()


def test_only_visible_thumbnails_are_fetched(qtbot, window, fetched):
    entries = tuple(
        Media(f"https://x.test/{i}", f"Video {i}", thumbnail=f"https://x.test/{i}.jpg")
        for i in range(500)
    )
    window.collection.show_collection(Collection("Long", entries))
    window.collection.show()
    qtbot.waitUntil(lambda: len(fetched) > 1, timeout=3000)
    qtbot.wait(200)
    assert len(fetched) < 20
    window.collection.list.scrollToBottom()
    qtbot.waitUntil(lambda: "https://x.test/499.jpg" in fetched, timeout=3000)


def test_missing_thumbnail_falls_back_and_is_not_requested_again(qtbot, window, fetched):
    loader = window.thumbnails
    assert loader.get("https://x.test/missing.jpg", "https://x.test/small.jpg") is None
    qtbot.waitUntil(lambda: not loader._pending, timeout=3000)
    assert loader.get("https://x.test/missing.jpg", "https://x.test/small.jpg") is not None
    assert fetched.count("https://x.test/missing.jpg") == 1


def test_large_thumbnails_are_reduced_and_bad_data_is_ignored():
    buffer = QBuffer()
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    picture(width=1920, height=1080).save(buffer, "JPG")
    assert thumbnails.decode(bytes(buffer.data())).width() == 640
    assert thumbnails.decode(b"<html>not a picture</html>").isNull()


def test_details_are_back_after_a_restart(qtbot, window, reopen):
    media = Media(watch("slowslowslo"), "Title", "Channel", 75.0)
    window.queue.add(Job(media, DownloadOptions(), Path(window.settings.destination)))
    row = reopen()._rows.popitem()[1]
    assert row.job.media == media
    assert row.source.full_text().startswith("Channel  ·  ")
    assert row.picture._badge == "1:15"


def test_small_window_shows_the_list_instead_of_the_queue(qtbot, window):
    window.resize(820, 560)
    window._receive("https://www.youtube.com/playlist?list=abc")
    window.submit()
    qtbot.waitUntil(window.collection.isVisible, timeout=5000)
    assert not window.queue_section.isVisible()
    window.resize(820, 760)
    assert window.queue_section.isVisible()
    window.resize(820, 560)
    window._close_collection()
    assert window.queue_section.isVisible()


def test_preview_title_uses_two_lines_without_moving_the_window(qtbot, window):
    preview, title = window.preview, window.preview.title
    height = preview.height()

    def lines(text):
        preview.show_media(Media("https://x.test/v", text))
        assert preview.height() == height
        assert title.full_text() == text
        shown = title.text().split("\n")
        assert all(title.fontMetrics().horizontalAdvance(x) <= title.width() for x in shown)
        return shown

    assert lines("Short") == ["Short"]
    assert " ".join(lines("Last To Leave Grocery Store, Wins $250,000")).endswith("$250,000")
    first, second = lines("word " * 60)
    assert first.endswith("word") and second.endswith("…")
    assert len(lines("x" * 300)) == 2
