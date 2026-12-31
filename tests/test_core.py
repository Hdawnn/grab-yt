import json

import pytest

from ytdownloader.core.errors import explain
from ytdownloader.core.media import (
    Collection,
    format_duration,
    format_size,
    is_video_inside_playlist,
    normalize_query,
    parse,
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
    with pytest.raises(ValueError, match="invalide"):
        DownloadOptions(Kind.AUDIO, "mp4")


def test_url_cannot_be_read_as_an_option(tmp_path):
    command = download_command("--exec=x", DownloadOptions(), NetworkOptions(), tmp_path, tmp_path)
    assert command[-2:] == ["--", "--exec=x"]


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


# --- Requêtes et métadonnées --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (" https://youtu.be/abc ", "https://youtu.be/abc"),
        ("youtube.com/watch?v=abc", "https://youtube.com/watch?v=abc"),
        ("https://www.youtube.com/@chaine", "https://www.youtube.com/@chaine/videos"),
        ("https://www.youtube.com/@chaine/shorts", "https://www.youtube.com/@chaine/shorts"),
        ("lofi hip hop", "ytsearch15:lofi hip hop"),
        ("--exec rm", "ytsearch15:--exec rm"),
    ],
)
def test_normalize_query(text, expected):
    assert normalize_query(text) == expected


@pytest.mark.parametrize("text", ["", "file:///etc/passwd", "ftp://x/y"])
def test_normalize_query_rejects(text):
    with pytest.raises(ValueError):
        normalize_query(text)


def test_video_inside_playlist():
    assert is_video_inside_playlist("https://www.youtube.com/watch?v=a&list=b")
    assert is_video_inside_playlist("https://youtu.be/a?list=b")
    assert not is_video_inside_playlist("https://www.youtube.com/playlist?list=b")


def test_qualities_use_usual_tiers():
    formats = [
        {"width": 1920, "height": 800, "vcodec": "vp9"},  # cinéma
        {"width": 1280, "height": 534, "vcodec": "vp9"},
        {"width": 160, "height": 90, "vcodec": "none", "ext": "mhtml"},
        {"height": None, "vcodec": "none"},
    ]
    assert parse({"title": "x", "formats": formats}).qualities == (("1080p", 800), ("720p", 534))
    vertical = [{"width": 1080, "height": 1920, "vcodec": "avc1"}]
    assert parse({"title": "x", "formats": vertical}).qualities == (("1080p", 1080),)


def test_collection_skips_unusable_entries():
    data = {
        "title": "P",
        "entries": [
            None,
            {"title": "[Private video]", "url": "u"},
            {"title": "Onglet", "url": "u", "ie_key": "YoutubeTab"},
            {"title": "Bon", "url": "https://y/1", "duration": 61},
        ],
    }
    result = parse(data)
    assert isinstance(result, Collection)
    assert [m.title for m in result.entries] == ["Bon"]
    with pytest.raises(ValueError, match="Aucune"):
        parse({"entries": []})


def test_human_formats():
    assert [format_duration(s) for s in (None, 61, 3661.5)] == ["", "1:01", "1:01:01"]
    assert [format_size(s) for s in (10, 2048, 5 * 1024**3)] == ["10 o", "2.0 Ko", "5.0 Go"]


# --- Progression --------------------------------------------------------------------------------


def test_progress_is_weighted_and_monotonic():
    tracker = ProgressTracker()
    tracker.feed('@@I ["1+2",[{"format_id":"1","filesize":75},{"format_id":"2","filesize":25}]]')
    seen = []
    for line in (
        '@@P ["1",50,100,NA,10,5]',
        '@@P ["1",10,NA,100,NA,NA]',  # l'estimation de yt-dlp peut reculer
        '@@P ["1",100,100,NA,10,0]',
        "@@P [NA,100,100,NA,10,0]",  # sous-titres
        '@@P ["2",50,100,NA,10,5]',
    ):
        assert tracker.feed(line)
        seen.append(tracker.fraction)
    assert seen == [0.375, 0.375, 0.75, 0.75, 0.875]


def test_single_track_steps_and_file():
    tracker = ProgressTracker()
    tracker.feed('@@I ["18",NA]')
    tracker.feed('@@P ["18",1,4,NA,NA,NA]')
    assert tracker.fraction == 0.25
    tracker.feed('@@S ["started","ExtractAudio"]')
    assert tracker.step == "Conversion audio"
    tracker.feed('@@F ["C:\\\\été\\\\a.mp3"]')
    assert (tracker.filepath, tracker.fraction) == ("C:\\été\\a.mp3", 1.0)


def test_malformed_lines_are_plain_log():
    tracker = ProgressTracker()
    assert not tracker.feed("@@P cassé")
    assert not tracker.feed("@@P [1]")
    assert not tracker.feed("ERROR: boum")
    assert tracker.error == "boum"


def test_explain():
    assert "Cookies" in explain("[youtube] x: Sign in to confirm you’re not a bot")
    assert "privée" in explain("[youtube] x: Private video. Sign in if you've been granted")
    assert explain("[generic] Truc inconnu") == "Truc inconnu"
    assert explain("").startswith("Échec")


# --- Réglages -----------------------------------------------------------------------------------


def test_settings_round_trip(tmp_path):
    path = tmp_path / "sous" / "settings.json"
    Settings(destination="/x", parallel_downloads=5).save(path)
    assert Settings.load(path) == Settings(destination="/x", parallel_downloads=5)


def test_settings_survive_bad_content(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{cassé")
    assert Settings.load(path) == Settings()
    path.write_text(json.dumps({"parallel_downloads": 99, "rate_limit_kib": "a", "inconnu": 1}))
    assert Settings.load(path) == Settings(parallel_downloads=8)
