"""The tracks of a typical YouTube video, as yt-dlp describes them."""

AV1, VP9, HDR, H264 = "av01.0.08M.08", "vp9", "vp09.02.51.10.01.09.16.09.00", "avc1.640028"
AAC, OPUS = "mp4a.40.2", "opus"


def video(number, extension, height, codec, megabytes, fps=30, **more):
    return {
        "format_id": str(number),
        "ext": extension,
        "width": height * 16 // 9,
        "height": height,
        "fps": fps,
        "vcodec": codec,
        "acodec": "none",
        "dynamic_range": "SDR",
        "filesize": megabytes * 10**6,
        "tbr": megabytes * 40,
        "protocol": "https",
        "url": f"https://media.test/{number}",
        **more,
    }


def audio(number, extension, codec, megabytes, language=10, **more):
    return {
        "format_id": str(number),
        "ext": extension,
        "vcodec": "none",
        "acodec": codec,
        "asr": 48000 if codec == OPUS else 44100,
        "audio_channels": 2,
        "filesize": megabytes * 10**6,
        "tbr": megabytes * 40,
        "language_preference": language,
        "protocol": "https",
        "url": f"https://media.test/{number}",
        **more,
    }


INFO = {
    "id": "x",
    "title": "Typical",
    "webpage_url": "https://www.youtube.com/watch?v=x",
    "extractor": "youtube",
    "extractor_key": "Youtube",
    "duration": 200,
    "formats": [
        {
            "format_id": "sb0",
            "ext": "mhtml",
            "vcodec": "none",
            "acodec": "none",
            "url": "https://media.test/sb0",
            "protocol": "mhtml",
            "width": 48,
            "height": 27,
        },
        audio("140-1", "m4a", AAC, 3.2, language=-1),  # dubbed
        audio("251-1", "webm", OPUS, 3.9, language=-1),
        audio(249, "webm", OPUS, 1.2),
        audio(140, "m4a", AAC, 3),
        audio(251, "webm", OPUS, 3.5),
        video(160, "mp4", 144, "avc1.4d400c", 2),
        video(278, "webm", 144, VP9, 1.9),
        video(134, "mp4", 360, "avc1.4d401e", 9),
        video(18, "mp4", 360, "avc1.42001E", 14, acodec=AAC, asr=44100, audio_channels=2),
        video(243, "webm", 360, VP9, 8),
        video(396, "mp4", 360, AV1, 6),
        video(136, "mp4", 720, H264, 40),
        video(247, "webm", 720, VP9, 30),
        video(298, "mp4", 720, H264, 55, fps=60),
        video(302, "webm", 720, VP9, 50, fps=60),
        video(299, "mp4", 1080, H264, 110, fps=60),
        video(303, "webm", 1080, VP9, 80, fps=60),
        video(399, "mp4", 1080, AV1, 60, fps=60),
        video(335, "webm", 1080, HDR, 95, fps=60, dynamic_range="HDR10"),
        video(308, "webm", 1440, VP9, 210, fps=60),
        video(400, "mp4", 1440, AV1, 150, fps=60),
        video(315, "webm", 2160, VP9, 520, fps=60),
        video(401, "mp4", 2160, AV1, 330, fps=60),
        video(337, "webm", 2160, HDR, 600, fps=60, dynamic_range="HDR10"),
    ],
}
