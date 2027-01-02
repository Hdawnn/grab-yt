import gc
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QBuffer, QPoint, QPointF, Qt
from PySide6.QtGui import QClipboard, QColor, QDesktopServices, QGuiApplication, QImage, QWheelEvent
from PySide6.QtWidgets import QApplication, QMessageBox

from ytdownloader.core.engine import Engine, EngineError
from ytdownloader.core.formats import Track
from ytdownloader.core.media import Collection, Media
from ytdownloader.core.options import DownloadOptions, Kind
from ytdownloader.core.settings import Settings
from ytdownloader.core.store import load_queue
from ytdownloader.core.updates import Update
from ytdownloader.ui import background, main_window, thumbnails, updater
from ytdownloader.ui.background import EngineInstaller
from ytdownloader.ui.downloads import Job, State
from ytdownloader.ui.main_window import MainWindow
from ytdownloader.ui.notifier import Notifier
from ytdownloader.ui.settings_dialog import SettingsDialog


class FakePaths:
    def base_command(self):
        return [sys.executable, str(Path(__file__).parent / "fake_ytdlp.py")]


class FakeEngine(Engine):
    fresh = offline = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.requests = []

    def missing(self):
        return []

    def update_due(self):
        return False

    def checked_within(self, seconds):
        return self.fresh

    def install(self, names, progress):
        self.requests.append(names)
        if self.offline:
            raise EngineError("No connection")
        return names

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
    monkeypatch.setattr(background, "quick_details", quick_details)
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


def quick_details(url):
    if "lookupslow" not in url:
        raise EngineError("no answer")
    return Media(url, "Quick title", "Quick channel")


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


def test_title_appears_before_the_lookup_ends(qtbot, window):
    window._receive(watch("lookupslow0"))
    title, author = window.preview.title, window.preview.author
    qtbot.waitUntil(lambda: title.full_text() == "Quick title", timeout=700)
    assert author.full_text() == "Quick channel"
    assert window._prefetch.running
    window.download_button.click()
    row = window._rows[window.queue.jobs[0]]
    assert row.title.full_text() == "Quick title"
    qtbot.waitUntil(lambda: row.height() == row.sizeHint().height(), timeout=500)
    assert row.bar.maximum() == 0  # moves by itself while there is nothing to measure
    wait_done(qtbot, window)


def test_title_found_after_the_click_reaches_the_queue(qtbot, window):
    window._receive(watch("lookupslow0"))
    window.download_button.click()
    row = window._rows[window.queue.jobs[0]]
    qtbot.waitUntil(lambda: row.title.full_text() == "Quick title", timeout=700)
    assert window.preview.title.full_text() == "Quick title"
    wait_done(qtbot, window)


def test_downloaded_video_stays_in_the_preview(qtbot, window, fetched):
    window._receive(watch("prefetched0"))
    window.download_button.click()
    qtbot.waitUntil(lambda: shown(window.preview.picture) == "#ff0000", timeout=3000)
    wait_done(qtbot, window)
    assert window.url.text() == ""
    assert window.preview.title.full_text() == "Real title"
    assert shown(window.preview.picture) == "#ff0000"
    assert window._rows[window.queue.jobs[0]].bar.maximum() == 1000
    window.clear.click()
    assert window.preview.title.full_text() == "No video yet"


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


def test_refused_pieces_fall_back_to_one_connection(qtbot, window):
    window.settings.split_downloads = True
    window.queue.add(job(window, "refused1"))
    wait_done(qtbot, window)
    first = window.queue.jobs[0]
    assert first.split_refused and not first.message
    window.queue.add(job(window, "refused2"))  # the next ones do not even try
    wait_done(qtbot, window, 2)
    assert not window.queue.jobs[1].split_refused


def test_file_started_by_an_older_version_goes_on_alone(qtbot, window):
    window.settings.split_downloads = True
    started = Job(Media(watch("refused0000"), "x"), DownloadOptions(), Path("unused"))
    started.destination = Path(window.settings.destination)
    parts = started._work_dir = started.destination / ".parts"
    (parts / "parts").mkdir(parents=True)
    (parts / "parts" / "x.mp4.part").write_text("beginning")
    window.queue.add(started)
    wait_done(qtbot, window)
    assert not started.split_refused  # pieces were not asked for


def test_engine_waits_for_the_next_link(qtbot, window):
    spare = window._spare
    assert spare.running
    window._receive(watch("prefetched0"))
    assert window._prefetch is spare
    qtbot.waitUntil(lambda: not spare.running, timeout=5000)
    assert isinstance(spare.result, Media)
    following = window._spare
    assert following is not spare and following.running
    window.settings.cookies_browser = "firefox"
    window._apply_settings()  # one started with the former settings is of no use
    assert not following.running
    assert "firefox" in window._spare.command
    last = window._spare
    window.close()
    assert window._spare is None and not last.running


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
    assert row.source.full_text().startswith("Channel    ")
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


# --- Repair -------------------------------------------------------------------------------------


@pytest.mark.parametrize("situation", ["updated", "already fresh", "offline"])
def test_refused_download_gets_a_second_chance(qtbot, window, situation):
    window.engine.fresh = situation == "already fresh"
    window.engine.offline = situation == "offline"
    window.queue.add(job(window, "outdated"))
    wait_done(qtbot, window)
    assert window.engine.requests == ([] if situation == "already fresh" else [["yt-dlp"]])
    assert not window.queue.jobs[0].message


def test_second_chance_is_given_once(qtbot, window):
    window.queue.add(job(window, "outdated-forever"))
    (refused,) = window.queue.jobs
    qtbot.waitUntil(lambda: refused.state is State.FAILED, timeout=8000)
    assert "up-to-date tools" in refused.message
    assert len(window.engine.requests) == 1
    window._rows[refused].retry.click()  # the user insists: the tools are checked again
    qtbot.waitUntil(lambda: len(window.engine.requests) == 2, timeout=8000)
    qtbot.waitUntil(lambda: refused.state is State.FAILED, timeout=8000)


def test_held_download_can_be_cancelled_and_is_saved(qtbot, window, reopen):
    window.installer.busy = True  # an update that takes its time
    window.queue.add(job(window, "outdated"), job(window, "outdated2"))
    first, second = window.queue.jobs
    qtbot.waitUntil(lambda: first.on_hold and second.on_hold, timeout=8000)
    assert window._rows[first].status.full_text().startswith("Updating the tools")
    first.cancel()
    window.queue.release_held()
    assert first.state is State.CANCELLED
    wait = job(window, "outdated3")
    window.queue.add(wait)
    qtbot.waitUntil(lambda: wait.on_hold, timeout=8000)
    again = reopen()
    qtbot.waitUntil(lambda: [j.state for j in again.queue.jobs][-1] is State.DONE, timeout=8000)


def test_other_failures_do_not_touch_the_tools(qtbot, window):
    window.queue.add(job(window, "fail"))
    qtbot.waitUntil(lambda: window.queue.jobs[0].state is State.FAILED, timeout=8000)
    assert not window.engine.requests


def test_list_is_loaded_again_after_an_update(qtbot, window):
    window.url.setText("https://x.test/listing-outdated")
    window.submit()
    qtbot.waitUntil(lambda: "up-to-date tools" in window.notice.text(), timeout=8000)
    assert window.engine.requests == [["yt-dlp"]]


# --- Copied links -------------------------------------------------------------------------------


@pytest.fixture
def copy(window, monkeypatch, qtbot):
    """Copy a text in another app, then come back to the window."""
    qtbot.waitUntil(window.isActiveWindow)
    monkeypatch.setattr(QClipboard, "ownsClipboard", lambda _: False)

    def copy(text):
        QGuiApplication.clipboard().setText(text)
        window._pick_up_link()

    yield copy
    QGuiApplication.clipboard().clear()


def test_copied_link_is_picked_up_once(qtbot, window, copy):
    copy(watch("copiedlink0"))
    assert window.url.text() == watch("copiedlink0")
    assert window._prefetch.running
    copy(watch("copiedlink1"))  # the first one was not touched: the new one takes its place
    assert window.url.text() == watch("copiedlink1")
    window.submit()
    window._pick_up_link()
    assert window.url.text() == ""
    wait_done(qtbot, window)


def test_copied_link_never_replaces_what_was_typed(window, copy):
    window.url.setText("my search")
    copy(watch("copiedlink2"))
    assert window.url.text() == "my search"
    window.url.clear()
    for text in ("a secret", "https://bank.test/account", watch("copiedlink2")):
        copy(text)
        assert window.url.text() == ""
    window.settings.detect_links = False
    copy(watch("copiedlink3"))
    assert window.url.text() == ""


def test_link_pasted_by_habit_is_not_doubled(qtbot, window, copy):
    copy(watch("copiedlink4"))
    window.url.setFocus()
    window.url.setCursorPosition(20)
    window.url.paste()
    assert window.url.text() == watch("copiedlink4")


# --- Qualities ----------------------------------------------------------------------------------


def qualities(window):
    combo = window.options.quality
    return [combo.itemText(i) for i in range(combo.count())]


def choose_quality(window, value):
    combo = window.options.quality
    combo.setCurrentIndex(combo.findData(value))
    combo.activated.emit(combo.currentIndex())


def test_qualities_follow_the_video(qtbot, window):
    assert "Up to 4320p" in qualities(window)
    choose_quality(window, 480)
    window._receive(watch("typical0000"))
    qtbot.waitUntil(lambda: "2160p, ~499 MB" in qualities(window), timeout=8000)
    assert len(qualities(window)) == 7
    assert qualities(window)[0] == "Best, ~499 MB"
    assert window.options.quality.currentText() == "360p, ~13 MB"  # there is no 480p
    assert window.options.options().quality == 360
    window.options.clip.setChecked(True)
    assert "2160p" in qualities(window)  # the size of a clip cannot be known
    window.options.clip.setChecked(False)
    window.options.set_kind(Kind.AUDIO)
    assert "320 kbps, ~7.6 MB" in qualities(window)
    window.options.set_kind(Kind.VIDEO)
    window.url.clear()
    window._start_prefetch()
    assert window.options.quality.currentText() == "Up to 480p"  # the choice itself is intact


def test_quality_is_remembered(qtbot, window, reopen):
    choose_quality(window, 720)
    window.options.set_kind(Kind.AUDIO)
    choose_quality(window, 192)
    window.options.format.setCurrentIndex(window.options.format.findData("flac"))
    window.options.format.setCurrentIndex(window.options.format.findData("mp3"))
    assert window.options.options().quality == 192
    again = reopen()
    assert again.options.options().quality == 192
    again.options.set_kind(Kind.VIDEO)
    assert again.options.options().quality == 720
    choose_quality(again, None)
    assert again.settings.video_quality == 0


def test_unusual_height_is_remembered_as_what_it_stands_for(window):
    wide = Track(video="avc1", resolution=804)
    window.options.set_media(Media("https://x.test/a", "Wide", tracks=(wide,)))
    choose_quality(window, 804)
    assert window.settings.video_quality == 1080


# --- New versions -------------------------------------------------------------------------------


@pytest.fixture
def release(window, tmp_path, monkeypatch):
    """Publishes version 9.0; returns what gets installed."""
    installed = []
    monkeypatch.setattr(updater, "find_update", lambda *_: Update("9.0", "https://x.test/f", "0"))
    monkeypatch.setattr(updater, "fetch_update", lambda *_: tmp_path / "setup")
    monkeypatch.setattr(main_window, "install_update", lambda *args: installed.append(args))
    window.updater._file = "setup"
    return installed


def test_app_updates_in_one_click(qtbot, window, release):
    assert window.update_button.isHidden()
    window.updater.check()
    qtbot.waitUntil(window.update_button.isVisible)
    assert window.update_button.text() == "Update to 9.0"
    window.update_button.click()
    qtbot.waitUntil(window.isHidden)
    assert release == [(window.updater.path, os.getpid(), Path(sys.executable))]


def test_update_waits_for_the_downloads(qtbot, window, release, monkeypatch):
    window.updater.check()
    qtbot.waitUntil(window.update_button.isVisible)
    window.queue.add(job(window, "slow"))
    window.update_button.click()
    qtbot.waitUntil(lambda: window.update_button.text() == "Restart to update")
    assert window.isVisible()
    assert not release
    monkeypatch.setattr(QMessageBox, "question", lambda *_: pytest.fail("asked for nothing"))
    window.update_button.click()
    assert window.isHidden()
    assert len(load_queue(window._queue_path)) == 1


def test_failed_update_can_be_tried_again(qtbot, window, release, monkeypatch):
    def broken(*_):
        raise EngineError("No connection")

    working = updater.fetch_update
    monkeypatch.setattr(updater, "fetch_update", broken)
    window.updater.check()
    qtbot.waitUntil(window.update_button.isVisible)
    window.update_button.click()
    qtbot.waitUntil(lambda: "No connection" in window.notice.text())
    assert window.update_button.isEnabled()
    assert window.update_button.text() == "Update to 9.0"
    monkeypatch.setattr(updater, "fetch_update", working)
    window.update_button.click()
    qtbot.waitUntil(window.isHidden)
    assert len(release) == 1


def test_portable_copy_opens_the_download_page(qtbot, window, release, monkeypatch):
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    monkeypatch.setattr(updater, "find_update", lambda *_: Update("9.0"))
    window.updater.check()
    qtbot.waitUntil(window.update_button.isVisible)
    window.update_button.click()
    assert opened == ["https://github.com/Hdawnn/grab-yt/releases/latest"]
    assert window.isVisible()


def test_nothing_is_looked_up_from_source_or_without_news(qtbot, window, release, monkeypatch):
    window.updater._file = None
    window.updater.check()
    assert not window.updater._busy
    window.updater._file = "setup"
    monkeypatch.setattr(updater, "find_update", lambda *_: None)
    window.updater.check()
    qtbot.waitUntil(lambda: not window.updater._busy)
    assert window.update_button.isHidden()


@pytest.mark.parametrize("width", [820, 940, 1400])
def test_options_are_never_cut(window, width):
    window.show()
    window.resize(width, 700)
    QApplication.processEvents()
    assert window.width() == width
    assert window.options.width() >= window.options.minimumSizeHint().width()
    assert 240 <= window.preview.picture.width() <= 330


def test_color_is_saved_with_the_settings(qtbot, window, monkeypatch):
    def choose(dialog):
        dialog._on_color_picked("#1d3a31")
        dialog.accept()

    monkeypatch.setattr(SettingsDialog, "exec", choose)
    window._open_settings()
    assert Settings.load(window._settings_path).color == "#1d3a31"


# --- Animations -----------------------------------------------------------------------------


def test_a_single_row_opens_then_closes_gently(window, qtbot):
    window.queue._paused = True  # only the rows matter here
    window._enqueue([job(window, "a")])
    (row,) = window._rows.values()
    assert row.maximumHeight() < 20
    row.job.state = State.RUNNING  # while the row opens
    row.refresh()
    assert row.bar.y() > row.status.y() > row.title.y() > 0
    qtbot.waitUntil(lambda: row.maximumHeight() > 10_000, timeout=1000)
    assert row.layout().isEnabled()
    qtbot.waitUntil(lambda: row.height() == row.sizeHint().height() > 60, timeout=500)
    row.job.state = State.CANCELLED
    gone = []
    row.destroyed.connect(lambda: gone.append(True))
    window.queue.remove(row.job)
    assert row.height() > 0
    qtbot.waitUntil(lambda: bool(gone), timeout=1000)
    assert not window._rows


def test_many_rows_appear_at_once(window):
    window.queue._paused = True  # only the rows matter here
    window._enqueue([job(window, str(n)) for n in range(3)])
    assert all(row.maximumHeight() > 10_000 for row in window._rows.values())


def test_progress_glides_forward_and_never_back(window, qtbot):
    window.queue._paused = True  # only the rows matter here
    one = job(window, "a")
    window._enqueue([one])
    row = window._rows[one]
    one.state = State.RUNNING
    one.tracker.fraction = 0.1
    row.refresh()
    one.tracker.fraction = 0.6
    row.refresh()
    assert row.bar.value() < 600
    qtbot.waitUntil(lambda: row.bar.value() == 600, timeout=1000)
    one.tracker.fraction = 0.2
    row.refresh()
    assert row.bar.value() == 200
    one.state = State.CANCELLED


def test_button_under_the_mouse_changes_gradually(window, qtbot, monkeypatch):
    button = window.download_button
    monkeypatch.setattr(button, "underMouse", lambda: True)
    shades = set()
    button._fade.valueChanged.connect(
        lambda _: shades.add(button.grab().toImage().pixelColor(8, 20).name())
    )
    button._fade.run(0.0, 1.0)
    qtbot.waitUntil(lambda: not button._fade.running, timeout=1000)
    assert button._hover == 1.0
    assert len(shades) > 1


def test_wheel_over_a_long_queue(window, qtbot):
    window.queue._paused = True
    window._enqueue([job(window, str(n)) for n in range(30)])
    bar = window._rows_view.parent().parent().verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > 1000, timeout=1000)
    gc.collect()
    view = window._rows_view.parent()
    place = QPointF(50, 20)
    QApplication.sendEvent(
        view,
        QWheelEvent(
            place,
            view.mapToGlobal(place),
            QPoint(),
            QPoint(0, -120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        ),
    )
    assert bar.value() < 30
    qtbot.waitUntil(lambda: bar.value() == 60, timeout=1000)
