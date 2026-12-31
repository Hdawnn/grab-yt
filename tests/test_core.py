import json

import pytest

from ytdownloader.core.errors import explain
from ytdownloader.core.media import (
    Collection,
    format_duration,
    format_size,
    parse_query,
    parse_result,
)
from ytdownloader.core.options import (
    AUDIO_FORMATS,
    VIDEO_FORMATS,
    DownloadOptions,
    Kind,
    NetworkOptions,
    download_command,
    format_args,
    output_template,
    safe_folder_name,
)
from ytdownloader.core.progress import ProgressTracker
from ytdownloader.core.settings import Settings


def option(args, name):
    return args[args.index(name) + 1]


# --- Options ------------------------------------------------------------------------------------


def test_every_format_keeps_original_language_first():
    for kind, formats in ((Kind.VIDEO, VIDEO_FORMATS), (Kind.AUDIO, AUDIO_FORMATS)):
        for container in formats:
            args = format_args(DownloadOptions(kind, container))
            assert option(args, "-S").split(",")[0] == "lang"


def test_video_quality_and_subtitles():
    args = format_args(DownloadOptions(Kind.VIDEO, "mp4", 720, subtitles=("fr", "en")))
    assert "res:720" in option(args, "-S").split(",")
    assert option(args, "--sub-langs") == "fr,en"
    assert "--write-auto-subs" not in args


def test_audio_quality():
    assert option(format_args(DownloadOptions(Kind.AUDIO, "mp3", 192)), "--audio-quality") == "192K"
    assert option(format_args(DownloadOptions(Kind.AUDIO, "original")), "--audio-format") == "best"


@pytest.mark.parametrize(("kind", "container"), [(Kind.VIDEO, "webm"), (Kind.AUDIO, "wav")])
def test_thumbnail_is_skipped_where_unsupported(kind, container):
    assert "--embed-thumbnail" not in format_args(DownloadOptions(kind, container))


def test_invalid_format_is_rejected():
    with pytest.raises(ValueError, match="Invalid"):
        DownloadOptions(Kind.AUDIO, "mp4")


def test_download_source(tmp_path):
    common = ("--exec=x", DownloadOptions(), NetworkOptions(), tmp_path, tmp_path)
    assert download_command(*common)[-2:] == ["--", "--exec=x"]  # never read as an option
    info = tmp_path / "info.json"
    reused = download_command(*common, info_file=info)
    assert reused[-2:] == ["--load-info-json", str(info)]
    assert "--exec=x" not in reused


def test_cookie_file_wins_over_browser():
    args = NetworkOptions(500, "firefox", "c.txt").args()
    assert option(args, "--limit-rate") == "500K"
    assert option(args, "--cookies") == "c.txt"
    assert "--cookies-from-browser" not in args


def test_playlist_prefix_is_padded():
    assert output_template(DownloadOptions(), 7, 120).startswith("007 - ")
    assert output_template(DownloadOptions()).startswith("%(title)")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('a/b:c?"d"', "a_b_c__d_"),
        ("..", "Playlist"),
        ("CON", "_CON"),
        ("nul.txt", "_nul.txt"),
        ("Été 100%", "Été 100_"),
        ("../../etc", "_.._etc"),
    ],
)
def test_safe_folder_name(raw, expected):
    assert safe_folder_name(raw) == expected


# --- Queries and metadata -----------------------------------------------------------------------

VIDEO = "https://www.youtube.com/watch?v=aqz-KE-bpKQ"


@pytest.mark.parametrize(
    "text",
    [
        " https://youtu.be/aqz-KE-bpKQ?si=tracking ",
        "youtube.com/watch?v=aqz-KE-bpKQ&t=10s",
        "https://m.youtube.com/watch?app=desktop&v=aqz-KE-bpKQ",
        "https://music.youtube.com/watch?v=aqz-KE-bpKQ",
        "https://www.youtube.com/shorts/aqz-KE-bpKQ",
        "https://www.youtube.com/live/aqz-KE-bpKQ?feature=share",
    ],
)
def test_single_videos_need_no_lookup(text):
    query = parse_query(text)
    assert (query.url, query.is_video, query.playlist_url) == (VIDEO, True, "")


def test_video_inside_playlist_keeps_both():
    query = parse_query(f"{VIDEO}&list=PL123")
    assert (query.url, query.is_video) == (VIDEO, True)
    assert query.playlist_url == f"{VIDEO}&list=PL123"


@pytest.mark.parametrize(
    ("text", "expected", "is_channel"),
    [
        ("https://www.youtube.com/@name", "https://www.youtube.com/@name/videos", True),
        ("https://www.youtube.com/@name/shorts/", "https://www.youtube.com/@name/shorts", True),
        ("https://www.youtube.com/channel/UC1", "https://www.youtube.com/channel/UC1/videos", True),
        (
            "https://www.youtube.com/@name/playlists",
            "https://www.youtube.com/@name/playlists",
            False,
        ),
        ("https://youtube.com/playlist?list=PL1", "https://youtube.com/playlist?list=PL1", False),
        ("https://www.youtube.com/watch?v=short", "https://www.youtube.com/watch?v=short", False),
        ("https://vimeo.com/1", "https://vimeo.com/1", False),
        ("https://evil.test/watch?v=aqz-KE-bpKQ", "https://evil.test/watch?v=aqz-KE-bpKQ", False),
        ("lofi hip hop", "ytsearch15:lofi hip hop", False),
        ("--exec rm", "ytsearch15:--exec rm", False),
    ],
)
def test_other_queries(text, expected, is_channel):
    query = parse_query(text)
    assert (query.url, query.is_channel, query.is_video) == (expected, is_channel, False)


@pytest.mark.parametrize("text", ["", "file:///etc/passwd", "ftp://x/y"])
def test_parse_query_rejects(text):
    with pytest.raises(ValueError):
        parse_query(text)


def test_collection_skips_unusable_entries():
    data = {
        "title": "P",
        "entries": [
            None,
            {"title": "[Private video]", "url": "u"},
            {"title": "Tab", "url": "u", "ie_key": "YoutubeTab"},
            {"title": "Good", "url": "https://y/1", "duration": 61},
        ],
    }
    result = parse_result(data)
    assert isinstance(result, Collection)
    assert [m.title for m in result.entries] == ["Good"]
    with pytest.raises(ValueError, match="No videos"):
        parse_result({"entries": []})


def test_human_formats():
    assert [format_duration(s) for s in (None, 61, 3661.5)] == ["", "1:01", "1:01:01"]
    assert [format_size(s) for s in (10, 2048, 5 * 1024**3)] == ["10 B", "2.0 KB", "5.0 GB"]


# --- Progress -----------------------------------------------------------------------------------


def test_progress_is_weighted_and_monotonic():
    tracker = ProgressTracker()
    tracker.feed('@@I ["1+2",[{"format_id":"1","filesize":75},{"format_id":"2","filesize":25}]]')
    seen = []
    for line in (
        '@@P ["1",50,100,NA,10,5]',
        '@@P ["1",10,NA,100,NA,NA]',  # yt-dlp's estimate can go backwards
        '@@P ["1",100,100,NA,10,0]',
        "@@P [NA,100,100,NA,10,0]",  # subtitles
        '@@P ["2",50,100,NA,10,5]',
    ):
        assert tracker.feed(line)
        seen.append(tracker.fraction)
    assert seen == [0.375, 0.375, 0.75, 0.75, 0.875]


def test_single_track_steps_and_file():
    tracker = ProgressTracker()
    tracker.feed('@@I ["18",NA,"A title"]')
    assert tracker.title == "A title"
    tracker.feed('@@P ["18",1,4,NA,NA,NA]')
    assert tracker.fraction == 0.25
    tracker.feed('@@S ["started","ExtractAudio"]')
    assert tracker.step == "Converting audio"
    tracker.feed('@@F ["C:\\\\été\\\\a.mp3"]')
    assert (tracker.filepath, tracker.fraction) == ("C:\\été\\a.mp3", 1.0)


def test_malformed_lines_are_plain_log():
    tracker = ProgressTracker()
    assert not tracker.feed("@@P broken")
    assert not tracker.feed("@@P [1]")
    assert not tracker.feed("ERROR: boom")
    assert tracker.error == "boom"


def test_live_streams_are_refused():
    tracker = ProgressTracker()
    tracker.feed("[download] Some show does not pass filter (!is_live), skipping ..")
    assert "Live stream" in explain(tracker.error)


def test_explain():
    assert "cookies" in explain("[youtube] x: Sign in to confirm you are not a bot")
    assert "Private" in explain("[youtube] x: Private video. Sign in if you've been granted")
    assert explain("[generic] Odd thing") == "Odd thing"
    assert explain("").startswith("Unexpected")


# --- Settings -----------------------------------------------------------------------------------


def test_settings_round_trip(tmp_path):
    path = tmp_path / "sub" / "settings.json"
    Settings(destination="/x", parallel_downloads=5).save(path)
    assert Settings.load(path) == Settings(destination="/x", parallel_downloads=5)


def test_settings_survive_bad_content(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{broken")
    assert Settings.load(path) == Settings()
    path.write_text(json.dumps({"parallel_downloads": 99, "rate_limit_kib": "a", "unknown": 1}))
    assert Settings.load(path) == Settings(parallel_downloads=8)
