import json

import pytest

from ytdownloader.core.errors import explain, may_be_outdated
from ytdownloader.core.media import (
    Collection,
    format_duration,
    format_size,
    inserted_link,
    is_youtube_link,
    parse_queries,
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
    parse_clip,
    safe_folder_name,
    unique_path,
)
from ytdownloader.core.parts import PIECE, can_split
from ytdownloader.core.progress import ProgressTracker
from ytdownloader.core.settings import Settings
from ytdownloader.core.store import History, JobRecord, load_queue, save_queue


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
    common = ("--exec=x", DownloadOptions(), NetworkOptions(), tmp_path)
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


def test_file_names_are_clean_unless_asked_otherwise():
    assert output_template(DownloadOptions()) == "%(title).150B.%(ext)s"
    detailed = DownloadOptions(detailed_name=True)
    assert output_template(detailed) == "%(title).150B (%(height)sp) [%(id)s].%(ext)s"
    clip = output_template(DownloadOptions(clip=(80, 225)))
    assert clip == "%(title).150B (1.20-3.45).%(ext)s"  # Windows forbids colons


def test_unique_path_never_replaces_a_file(tmp_path):
    assert unique_path(tmp_path, "a.b.mp4").name == "a.b.mp4"
    (tmp_path / "a.b.mp4").touch()
    assert unique_path(tmp_path, "a.b.mp4").name == "a.b (2).mp4"
    (tmp_path / "a.b (2).mp4").touch()
    assert unique_path(tmp_path, "a.b.mp4").name == "a.b (3).mp4"


@pytest.mark.parametrize(
    ("start", "end", "expected", "text"),
    [
        ("1:20", "3:45", (80, 225), "1:20-3:45"),
        ("", "90", (0, 90), "0:00-1:30"),
        ("1:02:03", " ", (3723, None), "1:02:03-end"),
        ("80.5", "1:30,25", (80.5, 90.25), "1:20.5-1:30.25"),
    ],
)
def test_clip_times(start, end, expected, text):
    options = DownloadOptions(clip=parse_clip(start, end))
    assert options.clip == expected
    assert options.label == f"MP4    {text}"


@pytest.mark.parametrize(
    ("start", "end"),
    [("", ""), ("3:00", "2:00"), ("1", "1"), ("abc", ""), ("1:75", ""), ("-5", "")],
)
def test_clip_times_rejected(start, end):
    with pytest.raises(ValueError):
        parse_clip(start, end)


def test_clip_drops_extras_timed_on_the_whole_video():
    options = DownloadOptions(clip=(80, None), subtitles=("en",), skip_sponsors=True)
    args = format_args(options)
    assert option(args, "--download-sections") == "*80-inf"
    for unwanted in ("--embed-chapters", "--embed-subs", "--sponsorblock-remove"):
        assert unwanted not in args
    with pytest.raises(ValueError, match="MP4"):
        DownloadOptions(Kind.VIDEO, "mkv", clip=(1, 2))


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


def test_several_links():
    text = f"see {VIDEO},\nyoutu.be/aqz-KE-bpKQ https://vimeo.com/1; @x"
    assert [q.url for q in parse_queries(text)] == [VIDEO, "https://vimeo.com/1"]
    assert [q.url for q in parse_queries("lofi hip hop")] == ["ytsearch15:lofi hip hop"]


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


def test_clip_progress_comes_from_ffmpeg():
    tracker = ProgressTracker()
    line = "frame=  100 fps=0.0 q=-1.0 size=      80KiB time=00:01:05.50 bitrate=  82.0kbits/s"
    assert tracker.feed(line)
    assert tracker.fraction == 0  # length still unknown
    tracker.feed('@@I ["v+a",NA,"T",60,71]')
    tracker.feed(line)
    assert tracker.fraction == 1.0
    tracker = ProgressTracker()
    tracker.feed('@@I ["v+a",NA,"T",60,191]')
    tracker.feed(line)
    assert tracker.fraction == 0.5


def test_clip_beyond_the_end_is_explained():
    tracker = ProgressTracker()
    tracker.feed('@@I ["v+a",NA,"T",70,60]')
    tracker.feed("ERROR: ffmpeg exited with code 234")
    assert "after the end" in explain(tracker.error)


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


# --- Queue and history --------------------------------------------------------------------------


def record(tmp_path, **changes):
    options = DownloadOptions(Kind.AUDIO, "mp3", 192, subtitles=("en",), clip=(1.5, None))
    values = {
        "url": "https://x.test/é",
        "title": "Été",
        "options": options,
        "destination": tmp_path,
        "token": "0123456789ab",
        "state": "cancelled",
        "fraction": 0.4,
        "index": 3,
        "total": 12,
    }
    return JobRecord(**{**values, **changes})


def test_queue_round_trip(tmp_path):
    path = tmp_path / "queue.json"
    records = [record(tmp_path), record(tmp_path, options=DownloadOptions(), unchecked=True)]
    save_queue(path, records)
    assert load_queue(path) == records


def test_queue_skips_damaged_entries(tmp_path):
    path = tmp_path / "queue.json"
    assert load_queue(path) == []
    path.write_text("{broken")
    assert load_queue(path) == []
    good = record(tmp_path).to_dict()
    damaged = [
        None,
        {},
        {**good, "token": "../../home"},  # would be deleted with its folder
        {**good, "url": "--exec=x"},
        {**good, "state": "odd"},
        {**good, "options": {**good["options"], "container": "exe"}},
        {**good, "unknown": 1},
    ]
    path.write_text(json.dumps([*damaged, good]))
    assert load_queue(path) == [record(tmp_path)]


def test_history_only_trusts_existing_files(tmp_path):
    history, file = History(tmp_path / "history.json"), tmp_path / "a.mp4"
    key = ("https://x.test/1", DownloadOptions(), tmp_path)
    file.touch()
    history.add(key, file)
    reloaded = History(tmp_path / "history.json")
    assert reloaded.find(key) == file
    assert reloaded.find((key[0], DownloadOptions(quality=720), tmp_path)) is None
    file.unlink()
    assert reloaded.find(key) is None


def test_thumbnails_come_from_the_link_or_the_metadata():
    video = parse_result({"title": "A", "webpage_url": "https://youtu.be/aqz-KE-bpKQ"})
    assert video.preview == "https://i.ytimg.com/vi/aqz-KE-bpKQ/mqdefault.jpg"
    sizes = [{"url": f"https://x.test/{w}", "width": w} for w in (1920, 120, 720)]
    other = {"title": "B", "webpage_url": "https://x.test/v", "thumbnail": "https://x.test/any"}
    assert parse_result({**other, "thumbnails": sizes}).preview == "https://x.test/720"
    assert parse_result({**other, "thumbnails": sizes[1:2]}).preview == "https://x.test/any"
    assert parse_result({**other, "thumbnail": None}).preview == ""


def test_queue_saved_by_an_older_version_is_kept(tmp_path):
    entry = record(tmp_path).to_dict()
    for key in ("author", "duration", "thumbnail"):
        del entry[key]
    path = tmp_path / "queue.json"
    path.write_text(json.dumps([entry, {**entry, "duration": "long"}]))
    assert load_queue(path) == [record(tmp_path)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("https://youtu.be/abcdefghijk", True),
        ("youtube.com/watch?v=abcdefghijk&t=3", True),
        ("https://music.youtube.com/watch?v=abcdefghijk", True),
        ("https://www.youtube.com/playlist?list=PL1", True),
        ("https://www.youtube.com/@someone", True),
        ("https://www.youtube.com/feed/history", False),
        ("https://bank.test/?next=youtube.com/watch?v=abcdefghijk", False),
        ("look at https://youtu.be/abcdefghijk", False),
        ("https://youtu.be/abcdefghijk\nhttps://youtu.be/abcdefghijl", False),
        ("", False),
        ("https://youtu.be/" + "x" * 1000, False),
    ],
)
def test_youtube_links_are_recognised(text, expected):
    assert is_youtube_link(text) is expected


@pytest.mark.parametrize("position", [0, 14, 28])
def test_link_pasted_over_another(position):
    old, new = "https://youtu.be/abcdefghijk", "https://vimeo.com/1"
    for pasted in (new, old):
        assert inserted_link(old, old[:position] + pasted + old[position:]) == pasted
    assert inserted_link(old, f"{old} {new}") == ""  # typed on purpose, one after the other
    assert inserted_link(old, old + "&t=3") == inserted_link(old, old[:5]) == ""


def test_only_some_failures_call_for_newer_tools():
    unexpected = "[youtube] x: Oops; please report this. Confirm you are on the latest version"
    assert may_be_outdated(unexpected)
    assert may_be_outdated("unable to download video data: HTTP Error 403: Forbidden")
    for other in ("Private video. Sign in", "Sign in to confirm you\u2019re not a bot", "", "Odd"):
        assert not may_be_outdated(other)


@pytest.mark.parametrize("color", ["red", "#12", "#gggggg", "", 5])
def test_unusable_color_is_replaced(tmp_path, color):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"color": color, "notify": False}))
    settings = Settings.load(path)
    assert settings.color == Settings().color
    assert not settings.notify


def test_files_are_fetched_in_pieces_unless_the_speed_is_limited(tmp_path):
    def connections(**network):
        args = download_command("u", DownloadOptions(), NetworkOptions(**network), tmp_path)
        assert "--abort-on-unavailable-fragments" in args  # never a file with a hole
        return int(option(args, "--concurrent-fragments")), "youtube:formats=dashy" in args

    assert connections() == (4, True)
    assert connections(rate_limit_kib=500) == (1, False)
    assert connections(split=False) == (1, False)


@pytest.mark.parametrize(
    ("size", "pieces", "expected"),
    [
        (2 * PIECE, 2, True),
        (2 * PIECE, 1, False),  # stopped before the last piece was counted
        (PIECE + 5, 1, False),  # stopped while a piece was being written
        (PIECE, None, False),  # started with a single connection
    ],
)
def test_pieces_only_go_on_from_a_sound_file(tmp_path, size, pieces, expected):
    with (tmp_path / "t.f1.mp4.part").open("wb") as part:
        part.truncate(size)
    if pieces is not None:
        state = {"downloader": {"current_fragment": {"index": pieces}}}
        (tmp_path / "t.f1.mp4.ytdl").write_text(json.dumps(state))
    unfinished = tmp_path / "t.f1.mp4.part-Frag3.part"
    unfinished.write_text("x")
    assert can_split(tmp_path) is expected
    assert not unfinished.exists()
    assert can_split(tmp_path / "missing")


def test_progress_trusts_the_exact_size():
    tracker = ProgressTracker()
    tracker.feed(
        '@@I ["1+2",[{"format_id":"1","filesize":80},{"format_id":"2","filesize":20}],"t"]'
    )
    tracker.feed('@@P ["1",40,NA,400,10,99]')
    assert (tracker.fraction, tracker.eta) == (pytest.approx(0.4), 4)
    tracker = ProgressTracker()
    tracker.feed('@@I ["1",NA,"t",NA,NA,200]')
    tracker.feed('@@P ["1",50,NA,900,10,99]')
    assert tracker.fraction == 0.25
