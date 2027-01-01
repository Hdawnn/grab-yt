"""End-to-end chain with the real tools: `pytest -m network`.

A local DASH stream has the same structure as YouTube (separate video and audio tracks) without
depending on YouTube itself.
"""

import contextlib
import functools
import json
import re
import subprocess
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from PySide6.QtCore import QObject

from youtube_formats import INFO
from ytdownloader.core.engine import Engine
from ytdownloader.core.formats import audio_size, read_tracks, resolutions, video_size
from ytdownloader.core.media import Media, quick_details
from ytdownloader.core.options import DownloadOptions, Kind, NetworkOptions, format_args
from ytdownloader.ui.downloads import Job, State
from ytdownloader.ui.process import Lookup, waiting_command

pytestmark = pytest.mark.network
SUFFIX = ".exe" if sys.platform == "win32" else ""


class QuietHandler(SimpleHTTPRequestHandler):
    """File server with byte ranges, which video servers support and clips rely on."""

    def log_message(self, *args):
        pass

    def do_GET(self):
        path = Path(self.translate_path(self.path))
        wanted = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        if not wanted or not path.is_file():
            super().do_GET()
            return
        data = path.read_bytes()
        start, last = int(wanted[1]), len(data) - 1
        end = min(int(wanted[2]), last) if wanted[2] else last
        self.send_response(206)
        self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        with contextlib.suppress(OSError):  # ffmpeg closes the connection once served
            self.wfile.write(data[start : end + 1])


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


def probe(paths, file, entries):
    command = [str(paths.ffmpeg_dir / f"ffprobe{SUFFIX}"), "-v", "error", "-of", "csv=p=0"]
    command += ["-show_entries", entries, str(file)]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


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
    for _ in range(2):  # the second pass must not replace the first file
        job = Job(Media(f"{base_url}/{source}/clip.mpd", "clip"), options, destination)
        with qtbot.waitSignal(job.finished, timeout=60000):
            job.start(paths.base_command(), NetworkOptions())
        assert job.state is State.DONE, job.log
        assert not job.message, job.log
    first, second = sorted(destination.iterdir(), key=lambda p: len(p.name))
    assert (first.name, second.name) == (f"clip.{extension}", f"clip (2).{extension}")
    result = first
    assert result.suffix == f".{extension}"
    output = probe(paths, result, "stream=codec_name,height")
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
    assert [p.name for p in (tmp_path / "out").iterdir()] == ["clip.mp4"]


@pytest.fixture(scope="module")
def long_video(paths, base_url, tmp_path_factory):
    """One minute whose brightness tells the time, with a keyframe every ten seconds only."""
    folder = tmp_path_factory.mktemp("long")
    picture = "color=black:s=320x180:r=10:d=60,geq=lum='16+3*floor(T)':cb=128:cr=128"
    command = [str(paths.ffmpeg_dir / f"ffmpeg{SUFFIX}"), "-v", "error", "-f", "lavfi"]
    command += ["-i", picture, "-f", "lavfi", "-i", "sine=d=60", "-g", "100"]
    outputs = {
        "v.mp4": ["-map", "0:v", "-c:v", "libx264", "-preset", "ultrafast"],
        "v.webm": ["-map", "0:v", "-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8"],
        "a.m4a": ["-map", "1:a", "-c:a", "aac"],
        "cover.jpg": ["-map", "0:v", "-frames:v", "1"],
    }
    for name, arguments in outputs.items():
        subprocess.run([*command, *arguments, str(folder / name)], check=True)
    handler = functools.partial(QuietHandler, directory=str(folder))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    video = {"acodec": "none", "width": 320, "height": 180, "protocol": "http"}
    audio = {"vcodec": "none", "acodec": "mp4a.40.2", "protocol": "http"}
    yield {
        "id": "long",
        "title": "Long",
        "duration": 60,
        "extractor": "generic",
        "extractor_key": "Generic",
        "webpage_url": f"{url}/gone",
        "thumbnail": f"{url}/cover.jpg",
        "formats": [
            {"format_id": "a", "url": f"{url}/a.m4a", "ext": "m4a", **audio},
            {"format_id": "h", "url": f"{url}/v.mp4", "ext": "mp4", "vcodec": "avc1.42", **video},
            {"format_id": "v", "url": f"{url}/v.webm", "ext": "webm", "vcodec": "vp9", **video},
        ],
    }
    server.shutdown()


class KnownVideo(QObject):
    """A finished lookup whose content is already known."""

    running = False

    def __init__(self, info):
        super().__init__()
        self.raw, self.result = json.dumps(info).encode(), Media(info["webpage_url"], "Long")


def second_shown(paths, file, position):
    """Time in the source of the picture shown at `position` in the clip."""
    command = [str(paths.ffmpeg_dir / f"ffmpeg{SUFFIX}"), "-v", "error", "-i", str(file)]
    command += ["-vf", f"select=gte(t\\,{position}),format=yuv420p,scale=2:2", "-frames:v", "1"]
    picture = subprocess.run([*command, "-f", "rawvideo", "-"], check=True, capture_output=True)
    return round((picture.stdout[0] - 16) / 3)


@pytest.mark.parametrize("codec", ["h", "v"])
def test_real_clip_is_exact(qtbot, paths, long_video, tmp_path, codec):
    info = {
        **long_video,
        "formats": [f for f in long_video["formats"] if f["format_id"] in "a" + codec],
    }
    options = DownloadOptions(V, "mp4", clip=(13.5, 21.5))
    job = Job(Media(info["webpage_url"], "x"), options, tmp_path, lookup=KnownVideo(info))
    seen = []
    job.changed.connect(lambda: seen.append(job.tracker.fraction))
    with qtbot.waitSignal(job.finished, timeout=60000):
        job.start(paths.base_command(), NetworkOptions())
    assert (job.state, job.message) == (State.DONE, ""), job.log
    (file,) = tmp_path.iterdir()
    assert file.name == "Long (0.13.5-0.21.5).mp4"
    assert [second_shown(paths, file, t) for t in (0, 0.2, 0.8, 3, 7.7)] == [13, 13, 14, 16, 21]
    assert float(probe(paths, file, "format=duration")) == pytest.approx(8, abs=0.2)
    assert seen == sorted(seen)


def test_real_audio_clip_and_clip_beyond_the_end(qtbot, paths, long_video, tmp_path):
    for clip, state in (((50, None), State.DONE), ((70, 80), State.FAILED)):
        options = DownloadOptions(A, "mp3", clip=clip)
        lookup = KnownVideo(long_video)
        job = Job(Media(long_video["webpage_url"], "x"), options, tmp_path, lookup=lookup)
        with qtbot.waitSignal(job.finished, timeout=60000):
            job.start(paths.base_command(), NetworkOptions())
        assert job.state is state, job.log
    assert "after the end" in job.message
    job.discard_partial_files()
    (file,) = tmp_path.iterdir()
    assert float(probe(paths, file, "format=duration")) == pytest.approx(10, abs=0.2)


@pytest.mark.parametrize("container", ["mp4", "mkv", "webm"])
def test_predicted_size_matches_the_real_choice(paths, tmp_path, container):
    """Ask the real yt-dlp what it would pick, for every quality offered."""
    info = tmp_path / "info.json"
    info.write_text(json.dumps(INFO))
    tracks = read_tracks(INFO["formats"])
    sizes = {f["format_id"]: f.get("filesize", 0) for f in INFO["formats"]}
    running = {}
    for quality in (None, *resolutions(tracks, container)):
        command = [*paths.base_command(), *format_args(DownloadOptions(V, container, quality))]
        command += ["--simulate", "--print", "%(format_id)s", "--load-info-json", str(info)]
        running[quality] = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)
    for quality, process in running.items():
        chosen = process.communicate(timeout=60)[0].strip()
        expected = sum(sizes[number] for number in chosen.split("+"))
        assert expected, chosen
        assert video_size(tracks, container, quality) == expected, (quality, chosen)


def test_predicted_audio_matches_the_real_choice(paths, tmp_path):
    info = tmp_path / "info.json"
    info.write_text(json.dumps(INFO))
    tracks = read_tracks(INFO["formats"])
    sizes = {f["format_id"]: f.get("filesize", 0) for f in INFO["formats"]}
    for container in ("m4a", "opus", "original"):
        command = [*paths.base_command(), *format_args(DownloadOptions(A, container))]
        command += ["--simulate", "--print", "%(format_id)s", "--load-info-json", str(info)]
        answer = subprocess.run(command, check=True, capture_output=True, text=True).stdout
        assert audio_size(tracks, container, None, INFO["duration"]) == sizes[answer.strip()]


def test_real_engine_waits_for_a_link(qtbot, paths, base_url):
    """Two at once, as in the app, where the next one starts while the first is at work."""
    command = waiting_command(paths.base_command(), NetworkOptions())
    first, second = Lookup("", command, None), Lookup("", command, None)
    qtbot.wait(3000)
    for lookup in (first, second):
        assert lookup.running, lookup.error
        with qtbot.waitSignal(lookup.finished, timeout=20000):
            lookup.open(f"{base_url}/h264/clip.mpd")
        assert isinstance(lookup.result, Media), lookup.error


def test_quick_details_come_from_youtube():
    details = quick_details("https://www.youtube.com/watch?v=aqz-KE-bpKQ")
    assert "Big Buck Bunny" in details.title
    assert details.author
