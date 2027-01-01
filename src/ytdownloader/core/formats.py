"""Predicts which tracks yt-dlp will pick for a choice, and the size of the resulting file.

yt-dlp lists the tracks of a video from worst to best. The options sent by the app only change the
order of a few criteria, so applying these to the list gives the same answer as yt-dlp itself.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass

# From best to worst, as yt-dlp ranks them.
_VIDEO_CODECS = (r"av0?1", r"vp0?9\.0?2", r"vp0?9", r"[hx]265|he?vc?", r"[hx]264|avc", r"vp0?8")
_AUDIO_CODECS = (r"[af]lac", r"wav|aiff", r"opus", r"vorbis|ogg", r"aac", r"mp?4a?", r"mp3")
_RANGES = (r"dv", r"(hdr)?12", r"(hdr)?10\+", r"(hdr)?10", r"hlg")
_H264, _AAC, _OPUS = "avc1", "aac", "opus"
_MP3_BEST_KBPS = 245  # average of the variable bitrate used when no bitrate is chosen


@dataclass(frozen=True)
class Track:
    """One entry of the list; `video` and `audio` are empty when there is no such stream."""

    video: str = ""
    audio: str = ""
    extension: str = ""
    resolution: int = 0  # the smaller side, which is what "1080p" means for a vertical video too
    fps: float = 0
    dynamic_range: str = ""
    size: float = 0  # in bytes, 0 when unknown
    samples: int = 0  # per second, all channels together
    priority: tuple[float, float] = (-1, -1)  # the site's own preference, then the language


Tracks = tuple[Track, ...]


def read_tracks(formats: Iterable[dict]) -> Tracks:
    tracks = []
    for entry in formats:
        video, audio = (_codec(entry.get(key)) for key in ("vcodec", "acodec"))
        if not (video or audio) or entry.get("has_drm"):
            continue
        sides = [side for side in (entry.get("width"), entry.get("height")) if side]
        preference, language = entry.get("preference"), entry.get("language_preference")
        tracks.append(
            Track(
                video=video,
                audio=audio,
                extension=entry.get("ext") or "",
                resolution=int(min(sides, default=0)),
                fps=entry.get("fps") or 0,
                dynamic_range=(entry.get("dynamic_range") or "").lower(),
                size=entry.get("filesize") or entry.get("filesize_approx") or 0,
                samples=int((entry.get("asr") or 0) * (entry.get("audio_channels") or 2)),
                priority=(
                    -1 if preference is None else preference,
                    -1 if language is None else language,
                ),
            )
        )
    return tuple(tracks)


def resolutions(tracks: Tracks, container: str) -> tuple[int, ...]:
    """What the video really offers in this container, largest first."""
    found = {t.resolution for t in _candidates(tracks, container)[0] if t.resolution}
    return tuple(sorted(found, reverse=True))


def video_size(tracks: Tracks, container: str, resolution: int | None) -> float:
    """Size in bytes, or 0 when the site does not tell."""

    def order(track: Track) -> tuple:
        picture = (*track.priority, _up_to(track.resolution, resolution), track.fps)
        if container != "mp4":
            return picture
        standard = -_rank(track.dynamic_range, _RANGES)
        codecs = _up_to(_rank(track.video, _VIDEO_CODECS), _rank(_H264, _VIDEO_CODECS))
        sound = _up_to(_rank(track.audio, _AUDIO_CODECS), _rank(_AAC, _AUDIO_CODECS))
        return (*picture, standard, codecs, sound)

    videos, sounds = _candidates(tracks, container)
    video, sound = _best(videos, order), _best(sounds, order)
    if not video:
        return 0
    if video.audio or not sound:
        return video.size
    return video.size + sound.size if video.size and sound.size else 0


def audio_size(tracks: Tracks, container: str, kbps: int | None, duration: float | None) -> float:
    """Size in bytes, or 0 when it cannot be told in advance."""
    wanted = {"m4a": _AAC, "opus": _OPUS}.get(container)

    def order(track: Track) -> tuple:
        if not wanted:
            return track.priority
        codec = _up_to(_rank(track.audio, _AUDIO_CODECS), _rank(wanted, _AUDIO_CODECS))
        return (*track.priority, codec)

    source = _best([t for t in tracks if not t.video], order)
    if not source:
        return 0
    copied = {"m4a": r"aac|mp?4a?", "opus": r"opus", "mp3": r"mp3", "original": r""}
    if container in copied and re.match(copied[container], source.audio):
        return source.size
    seconds = duration or 0
    if container == "mp3":
        return (kbps or _MP3_BEST_KBPS) * 125 * seconds
    if container == "wav":
        return source.samples * 2 * seconds
    return 0


def _codec(name: str | None) -> str:
    """yt-dlp writes "none" for an absent stream, and nothing for an unknown codec."""
    return "" if name == "none" else (name or "unknown").lower()


def _candidates(tracks: Tracks, container: str) -> tuple[list[Track], list[Track]]:
    """Tracks the picture is chosen from, then those its sound may be added from."""
    incomplete = all(t.video and not t.audio for t in tracks)  # a video without any sound
    groups = [tracks]
    if container == "webm":  # any track will do when there is nothing in that format
        groups.insert(0, [t for t in tracks if t.extension == "webm"])
    for group in groups:
        videos, sounds = [t for t in group if t.video], [t for t in group if not t.video]
        if videos and sounds:
            return videos, sounds
        if complete := [t for t in videos if t.audio or incomplete]:
            return complete, []
    return [], []


def _best(tracks: list[Track], order: Callable[[Track], tuple]) -> Track | None:
    # The sort keeps the initial order of equal tracks, where the last one is the best.
    return sorted(tracks, key=order)[-1] if tracks else None


def _rank(name: str, patterns: tuple[str, ...]) -> int:
    position = next((i for i, p in enumerate(patterns) if re.match(p, name)), len(patterns))
    return len(patterns) - position


def _up_to(value: int, limit: int | None) -> tuple[int, int]:
    """Prefer the largest value within the limit, then the closest one above."""
    return (1, value) if limit is None or value <= limit else (0, -value)
