"""Turns the user's choices into yt-dlp arguments."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from .media import format_duration
from .progress import OUTPUT_ARGS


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

# Start and end in seconds; no end means "until the end of the video".
Clip = tuple[float, float | None]

# Containers in which yt-dlp can embed a thumbnail.
_THUMBNAIL_CONTAINERS = {"mp4", "mkv", "mp3", "m4a", "opus", "flac", "original"}
_CONNECTIONS = 4  # per download; more of them make sites refuse requests sooner
GAP = "    "  # between details shown on one line


@dataclass(frozen=True)
class DownloadOptions:
    kind: Kind = Kind.VIDEO
    container: str = "mp4"
    quality: int | None = None  # max height (video) or kbps (MP3); None = best
    embed_metadata: bool = True
    subtitles: tuple[str, ...] = ()
    auto_subtitles: bool = False
    skip_sponsors: bool = False
    clip: Clip | None = None
    detailed_name: bool = False  # add the resolution and the video ID to the file name

    def __post_init__(self) -> None:
        allowed = VIDEO_FORMATS if self.kind is Kind.VIDEO else AUDIO_FORMATS
        if self.container not in allowed:
            raise ValueError(f"Invalid format {self.container!r} for {self.kind}")
        if self.clip and self.kind is Kind.VIDEO and self.container != "mp4":
            # Without re-encoding, other containers can only be cut at a keyframe.
            raise ValueError("Video clips are only available as MP4")

    @property
    def label(self) -> str:
        name = "Original audio" if self.container == "original" else self.container.upper()
        parts = [name]
        if self.quality is not None:
            parts.append(f"{self.quality}{'p' if self.kind is Kind.VIDEO else ' kbps'}")
        if self.clip:
            parts.append(clip_label(self.clip))
        return GAP.join(parts)


@dataclass(frozen=True)
class NetworkOptions:
    rate_limit_kib: int = 0  # 0 = unlimited
    cookies_browser: str = ""
    cookies_file: str = ""
    split: bool = False  # fetch several pieces of a file at once

    @property
    def connections(self) -> int:
        # yt-dlp applies the speed limit to each connection, not to their sum.
        return 1 if self.rate_limit_kib > 0 or not self.split else _CONNECTIONS

    def args(self) -> list[str]:
        args = ["--socket-timeout", "20", "--retries", "10", "--fragment-retries", "10"]
        if self.connections > 1:
            # YouTube sends whole files: this makes yt-dlp ask for them in pieces.
            args += ["--extractor-args", "youtube:formats=dashy"]
        if self.rate_limit_kib > 0:
            args += ["--limit-rate", f"{self.rate_limit_kib}K"]
        if self.cookies_file:
            args += ["--cookies", self.cookies_file]
        elif self.cookies_browser:
            args += ["--cookies-from-browser", self.cookies_browser]
        return args


def parse_clip(start: str, end: str) -> Clip:
    """Read times such as 80, 1:20 or 1:02:03; an empty field means the start or the end."""
    first = _parse_time(start) if start.strip() else 0.0
    last = _parse_time(end) if end.strip() else None
    if last is not None and last <= first:
        raise ValueError("The clip must end after it starts.")
    if not first and last is None:
        raise ValueError("Enter where the clip starts or ends, for example 1:20.")
    return first, last


def _parse_time(text: str) -> float:
    match = re.fullmatch(r"(?:(?:(\d+):)?([0-5]?\d):)?(\d+(?:[.,]\d+)?)", text.strip())
    seconds = float(match[3].replace(",", ".")) if match else 0.0
    if not match or (match[2] and seconds >= 60):
        raise ValueError(f"“{text.strip()}” is not a time. Use a form like 1:20 or 1:02:03.")
    return int(match[1] or 0) * 3600 + int(match[2] or 0) * 60 + seconds


def clip_label(clip: Clip) -> str:
    start, end = clip
    return f"{_exact_time(start)}-{'end' if end is None else _exact_time(end)}"


def _exact_time(seconds: float) -> str:
    fraction = f"{seconds % 1:.3f}".rstrip("0")[1:].rstrip(".")
    return format_duration(seconds) + fraction


def format_args(options: DownloadOptions) -> list[str]:
    args = _video_args(options) if options.kind is Kind.VIDEO else _audio_args(options)
    if options.embed_metadata:
        args += ["--embed-metadata"]
        if options.container in _THUMBNAIL_CONTAINERS:
            args += ["--embed-thumbnail"]
    if options.clip:
        # Chapters, subtitles and sponsored segments keep the timing of the whole video.
        start, end = options.clip
        return [*args, "--download-sections", f"*{start}-{'inf' if end is None else end}"]
    if options.embed_metadata:
        args += ["--embed-chapters"]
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
    if options.subtitles and not options.clip:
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


def output_template(
    options: DownloadOptions, index: int | None = None, total: int = 0, title_bytes: int = 150
) -> str:
    prefix = f"{index:0{max(2, len(str(total)))}d} - " if index is not None else ""
    clip = f" ({clip_label(options.clip).replace(':', '.')})" if options.clip else ""
    details = ""
    if options.detailed_name:
        details = (" (%(height)sp)" if options.kind is Kind.VIDEO else "") + " [%(id)s]"
    return f"{prefix}%(title).{title_bytes}B{clip}{details}.%(ext)s"


def unique_path(folder: Path, name: str) -> Path:
    """Path that does not exist yet: `Title.mp4`, then `Title (2).mp4`."""
    candidate, stem, number = folder / name, Path(name), 2
    while candidate.exists():
        candidate = folder / f"{stem.stem} ({number}){stem.suffix}"
        number += 1
    return candidate


def _title_bytes(folder: Path) -> int:
    """Windows rejects paths beyond 260 characters, temporary suffixes included."""
    if sys.platform != "win32":
        return 150
    return min(150, max(40, 259 - len(str(folder)) - 75))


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
    work_dir: Path,
    index: int | None = None,
    total: int = 0,
    info_file: Path | None = None,
) -> list[str]:
    """Arguments for one download, without the executable path.

    Everything happens in `work_dir`, finished file included. `info_file` holds an earlier
    lookup, which spares yt-dlp from contacting the site again.
    """
    return [
        "--no-playlist",
        *("--match-filters", "!is_live"),  # a live stream would record until it ends
        "--ignore-errors",  # a missing subtitle must not cancel the video
        *("--concurrent-fragments", str(network.connections)),
        "--abort-on-unavailable-fragments",  # instead of leaving a hole in the file
        *network.args(),
        *format_args(options),
        *("-P", f"home:{work_dir / 'done'}", "-P", f"temp:{work_dir / 'parts'}"),
        *("-o", output_template(options, index, total, _title_bytes(work_dir))),
        *OUTPUT_ARGS,
        *(["--load-info-json", str(info_file)] if info_file else ["--", url]),
    ]
