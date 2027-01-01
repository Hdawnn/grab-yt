import pytest

from youtube_formats import AAC, INFO, OPUS, audio, video
from ytdownloader.core.formats import audio_size, read_tracks, resolutions, video_size
from ytdownloader.core.media import Media, format_estimate, parse_result

MB = 10**6
TRACKS = read_tracks(INFO["formats"])


def test_only_real_resolutions_are_offered():
    assert resolutions(TRACKS, "mp4") == (2160, 1440, 1080, 720, 360, 144)
    vertical = read_tracks([{**video(1, "mp4", 1920, "avc1", 5), "width": 1080}])
    assert resolutions(vertical, "mp4") == (1080,)
    assert resolutions((), "mp4") == ()


def test_webm_ignores_other_tracks_when_it_can():
    only_mp4_has_8k = [*INFO["formats"], video(571, "mp4", 4320, "av01", 900)]
    assert resolutions(read_tracks(only_mp4_has_8k), "webm")[0] == 2160
    assert resolutions(read_tracks(only_mp4_has_8k), "mkv")[0] == 4320
    no_webm = read_tracks([video(1, "mp4", 720, "avc1", 5), audio(2, "m4a", AAC, 1)])
    assert resolutions(no_webm, "webm") == (720,)
    assert video_size(no_webm, "webm", None) == 6 * MB


@pytest.mark.parametrize(
    ("container", "quality", "megabytes"),
    [
        ("mp4", 1080, 110 + 3),  # H.264 and AAC, in the original language
        ("mp4", 1440, 210 + 3),  # no H.264 there: VP9 comes before AV1
        ("mp4", 360, 14),  # already holds its sound
        ("mp4", 100, 2 + 3),  # nothing that small: the closest one above
        ("mp4", None, 520 + 3),  # standard colours rather than HDR
        ("webm", 720, 50 + 3.5),
    ],
)
def test_video_size(container, quality, megabytes):
    assert video_size(TRACKS, container, quality) == megabytes * MB


def test_video_size_without_separate_sound():
    whole = video(1, "mp4", 360, "avc1", 9, acodec=AAC)
    silent = [video(2, "mp4", 720, "avc1", 20), video(3, "webm", 480, "vp9", 7)]
    assert resolutions(read_tracks([whole, *silent]), "mp4") == (360,)  # 720p has no sound
    assert resolutions(read_tracks(silent), "mp4") == (720, 480)
    assert video_size(read_tracks(silent), "webm", None) == 7 * MB


def test_audio_size():
    assert audio_size(TRACKS, "m4a", None, 200) == 3 * MB
    assert audio_size(TRACKS, "original", None, 200) == 3.5 * MB
    assert audio_size(TRACKS, "mp3", 320, 200) == 8 * MB
    assert audio_size(TRACKS, "wav", None, 200) == 48000 * 2 * 2 * 200
    assert audio_size(TRACKS, "flac", None, 200) == 0
    assert audio_size(read_tracks([audio(1, "webm", OPUS, 3)]), "m4a", None, 200) == 0


def test_unknown_sizes_are_not_invented():
    unknown = read_tracks([{**video(1, "mp4", 720, "avc1", 5), "filesize": None}])
    assert video_size(unknown, "mp4", None) == 0
    partly = [video(1, "mp4", 720, "avc1", 5), {**audio(2, "m4a", AAC, 1), "filesize": None}]
    assert video_size(read_tracks(partly), "mp4", None) == 0
    assert video_size((), "mp4", None) == audio_size((), "mp3", 320, 10) == 0
    assert read_tracks([{}, {"vcodec": None, "acodec": None, "height": None}])[0].resolution == 0


def test_lookup_carries_the_tracks():
    media = parse_result(INFO)
    assert isinstance(media, Media)
    assert media.tracks == TRACKS


def test_estimates_are_rounded():
    assert [format_estimate(x) for x in (0, 1.26e9, 340e6, 3.2e6)] == [
        "",
        "~1.2 GB",
        "~324 MB",
        "~3.1 MB",
    ]
