"""End-to-end chain with the real tools: `pytest -m network`.

A local DASH stream has the same structure as YouTube (separate video and audio tracks) without
depending on YouTube itself.
"""

import functools
import subprocess
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest

from ytdownloader.core.engine import Engine
from ytdownloader.core.media import Media
from ytdownloader.core.options import DownloadOptions, Kind, NetworkOptions
from ytdownloader.ui.downloads import Job, State
from ytdownloader.ui.process import Lookup

pytestmark = pytest.mark.network
SUFFIX = ".exe" if sys.platform == "win32" else ""


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def paths(tmp_path_factory):
    engine = Engine(tmp_path_factory.mktemp("tools"))
    engine.install(list(engine.tools), lambda *_: None)
    return engine.paths()


@pytest.fixture(scope="module")
def base_url(paths, tmp_path_factory):
    folder = tmp_path_factory.mktemp("media")
    source = ["-f", "lavfi", "-i", "testsrc2=s=1280x720:r=10:d=2", "-f", "lavfi", "-i", "sine=d=2"]
    maps = ["-map", "0:v", "-map", "0:v", "-map", "1:a", "-s:v:0", "1280x720", "-s:v:1", "640x360"]
    codecs = {
        "h264": ["-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac"],
        "vp9": ["-c:v", "libvpx-vp9", "-cpu-used", "8", "-deadline", "realtime"],
    }
    codecs["vp9"] += ["-c:a", "libopus", "-dash_segment_type", "webm"]
    for name, codec in codecs.items():
        (folder / name).mkdir()
        output = ["-f", "dash", "-adaptation_sets", "id=0,streams=v id=1,streams=a", "clip.mpd"]
        command = [str(paths.ffmpeg_dir / f"ffmpeg{SUFFIX}"), "-v", "error", *source, *maps]
        subprocess.run([*command, *codec, *output], check=True, cwd=folder / name)
    handler = functools.partial(QuietHandler, directory=str(folder))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


V, A = Kind.VIDEO, Kind.AUDIO


@pytest.mark.parametrize(
    ("source", "options", "extension", "streams"),
    [
        ("h264", DownloadOptions(V, "mp4"), "mp4", {"h264,720", "aac"}),
        ("h264", DownloadOptions(V, "mp4", 360), "mp4", {"h264,360", "aac"}),
        ("vp9", DownloadOptions(V, "mkv"), "mkv", {"vp9,720", "opus"}),
        ("vp9", DownloadOptions(V, "webm"), "webm", {"vp9,720", "opus"}),
        ("h264", DownloadOptions(V, "webm"), "mkv", {"h264,720", "aac"}),
        ("vp9", DownloadOptions(A, "mp3", 192), "mp3", {"mp3"}),
        ("h264", DownloadOptions(A, "m4a"), "m4a", {"aac"}),
        ("vp9", DownloadOptions(A, "opus"), "opus", {"opus"}),
        ("vp9", DownloadOptions(A, "original"), "opus", {"opus"}),
        ("vp9", DownloadOptions(A, "flac"), "flac", {"flac"}),
        ("vp9", DownloadOptions(A, "wav"), "wav", {"pcm_s16le"}),
    ],
)
def test_real_download(qtbot, paths, base_url, tmp_path, source, options, extension, streams):
    destination = tmp_path / "été & co"
    for _ in range(2):  # the second pass finds the existing file
        job = Job(Media(f"{base_url}/{source}/clip.mpd", "clip"), options, destination)
        with qtbot.waitSignal(job.finished, timeout=60000):
            job.start(paths.base_command(), NetworkOptions())
        assert job.state is State.DONE, job.log
        assert not job.message, job.log
    (result,) = destination.iterdir()
    assert result.suffix == f".{extension}"
    probe = [str(paths.ffmpeg_dir / f"ffprobe{SUFFIX}"), "-v", "error", "-of", "csv=p=0"]
    probe += ["-show_entries", "stream=codec_name,height", str(result)]
    output = subprocess.run(probe, check=True, capture_output=True, text=True).stdout
    assert {line.strip().rstrip(",") for line in output.splitlines() if line.strip()} == streams


def test_real_failure_is_reported(qtbot, paths, base_url, tmp_path):
    job = Job(Media(f"{base_url}/missing", "x"), DownloadOptions(), tmp_path)
    with qtbot.waitSignal(job.finished, timeout=60000):
        job.start(paths.base_command(), NetworkOptions())
    assert job.state is State.FAILED
    assert "not found" in job.message


def test_real_lookup_is_reused(qtbot, paths, base_url, tmp_path):
    url = f"{base_url}/h264/clip.mpd"
    command = [*paths.base_command(), "--dump-single-json", "--flat-playlist", "--", url]
    lookup = Lookup(url, command, None)
    options = DownloadOptions(V, "mp4", 360)
    job = Job(Media(url, url), options, tmp_path / "out", lookup=lookup)
    with qtbot.waitSignal(job.finished, timeout=60000):
        job.start(paths.base_command(), NetworkOptions())
    assert job.state is State.DONE, job.log
    assert job.title == "clip"
    assert "Downloading webpage" not in job.log
    assert [p.name for p in (tmp_path / "out").iterdir()] == ["clip (360p) [clip].mp4"]
