"""Turns the user's choices into yt-dlp arguments."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class Kind(StrEnum):
    VIDEO = "video"
    AUDIO = "audio"


VIDEO_FORMATS = {
    "mp4": "MP4 (plays everywhere)",
    "mkv": "MKV (highest quality)",
    "webm": "WebM (VP9/AV1 + Opus)",
}
AUDIO_FORMATS = {
    "mp3": "MP3 (plays everywhere)",
    "m4a": "M4A / AAC",
    "opus": "Opus",
    "original": "Original (no re-encoding)",
    "flac": "FLAC",
    "wav": "WAV",
}
VIDEO_HEIGHTS = (4320, 2160, 1440, 1080, 720, 480, 360, 240, 144)
MP3_BITRATES = (320, 256, 192, 128)

# Containers in which yt-dlp can embed a thumbnail.
_THUMBNAIL_CONTAINERS = {"mp4", "mkv", "mp3", "m4a", "opus", "flac", "original"}


@dataclass(frozen=True)
class DownloadOptions:
    kind: Kind = Kind.VIDEO
    container: str = "mp4"
    quality: int | None = None  # max height (video) or kbps (MP3); None = best
    embed_metadata: bool = True
    subtitles: tuple[str, ...] = ()
    auto_subtitles: bool = False
    skip_sponsors: bool = False

    def __post_init__(self) -> None:
        allowed = VIDEO_FORMATS if self.kind is Kind.VIDEO else AUDIO_FORMATS
        if self.container not in allowed:
            raise ValueError(f"Invalid format {self.container!r} for {self.kind}")

    @property
    def label(self) -> str:
        name = "Original audio" if self.container == "original" else self.container.upper()
        if self.quality is None:
            return name
        return f"{name} · {self.quality}{'p' if self.kind is Kind.VIDEO else ' kbps'}"


@dataclass(frozen=True)
class NetworkOptions:
    rate_limit_kib: int = 0  # 0 = unlimited
    cookies_browser: str = ""
    cookies_file: str = ""

    def args(self) -> list[str]:
        args = ["--socket-timeout", "20", "--retries", "10", "--fragment-retries", "10"]
        if self.rate_limit_kib > 0:
            args += ["--limit-rate", f"{self.rate_limit_kib}K"]
        if self.cookies_file:
            args += ["--cookies", self.cookies_file]
        elif self.cookies_browser:
            args += ["--cookies-from-browser", self.cookies_browser]
        return args


def format_args(options: DownloadOptions) -> list[str]:
    args = _video_args(options) if options.kind is Kind.VIDEO else _audio_args(options)
    if options.embed_metadata:
        args += ["--embed-metadata", "--embed-chapters"]
        if options.container in _THUMBNAIL_CONTAINERS:
            args += ["--embed-thumbnail"]
    if options.skip_sponsors:
        args += ["--sponsorblock-remove", "sponsor,selfpromo,interaction"]
    return args


def _video_args(options: DownloadOptions) -> list[str]:
    # `lang` comes first: it protects the original audio track from automatic dubbing.
    resolution = f"res:{options.quality}" if options.quality else "res"
    if options.container == "mp4":
        # At equal resolution, H.264 + AAC in SDR plays on every device.
        args = ["-f", "bv*+ba/b", "-S", f"lang,{resolution},fps,+hdr,vcodec:h264,acodec:aac"]
        args += ["--merge-output-format", "mp4", "--remux-video", "mp4"]
    elif options.container == "webm":
        # MKV is the fallback when the source has no WebM track.
        args = ["-f", "bv*[ext=webm]+ba[ext=webm]/b[ext=webm]/bv*+ba/b"]
        args += ["-S", f"lang,{resolution},fps", "--merge-output-format", "webm/mkv"]
    else:
        args = ["-f", "bv*+ba/b", "-S", f"lang,{resolution},fps"]
        args += ["--merge-output-format", "mkv", "--remux-video", "mkv"]
    if options.subtitles:
        args += ["--write-subs", "--embed-subs", "--sub-langs", ",".join(options.subtitles)]
        if options.auto_subtitles:
            args += ["--write-auto-subs"]
    return args


def _audio_args(options: DownloadOptions) -> list[str]:
    # Picking a source already in the right codec avoids a lossy re-encode.
    source_codec = {"m4a": "lang,acodec:aac", "opus": "lang,acodec:opus"}
    target = "best" if options.container == "original" else options.container
    args = ["-f", "ba/b", "-S", source_codec.get(options.container, "lang")]
    args += ["--extract-audio", "--audio-format", target]
    if options.container == "mp3":
        args += ["--audio-quality", f"{options.quality}K" if options.quality else "0"]
    return args


def output_template(options: DownloadOptions, index: int | None = None, total: int = 0) -> str:
    """The ID and resolution keep two different files from sharing a name."""
    prefix = f"{index:0{max(2, len(str(total)))}d} - " if index is not None else ""
    height = " (%(height)sp)" if options.kind is Kind.VIDEO else ""
    return f"{prefix}%(title).150B{height} [%(id)s].%(ext)s"


_RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", re.IGNORECASE)


def safe_folder_name(name: str) -> str:
    """Folder name that is valid on both Windows and Linux."""
    cleaned = re.sub(r'[<>:"/\\|?*%$\x00-\x1f]', "_", name).strip(" .")[:80].strip(" .")
    if not cleaned:
        return "Playlist"
    return f"_{cleaned}" if _RESERVED.match(cleaned) else cleaned


def download_command(
    url: str,
    options: DownloadOptions,
    network: NetworkOptions,
    destination: Path,
    temp_dir: Path,
    index: int | None = None,
    total: int = 0,
    info_file: Path | None = None,
) -> list[str]:
    """Arguments for one download, without the executable path.

    `info_file` holds an earlier lookup, which spares yt-dlp from contacting the site again."""
    from .progress import OUTPUT_ARGS

    return [
        "--no-playlist",
        *("--match-filters", "!is_live"),  # a live stream would record until it ends
        "--ignore-errors",  # a missing subtitle must not cancel the video
        "--concurrent-fragments",
        "4",
        *network.args(),
        *format_args(options),
        *("-P", f"home:{destination}", "-P", f"temp:{temp_dir}"),
        *("-o", output_template(options, index, total)),
        *OUTPUT_ARGS,
        *(["--load-info-json", str(info_file)] if info_file else ["--", url]),
    ]
