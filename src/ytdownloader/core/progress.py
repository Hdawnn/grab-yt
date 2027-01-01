"""Reads yt-dlp's output, made machine-readable by dedicated templates."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

_PROGRESS, _STEP, _PLAN, _FILE = "@@P ", "@@S ", "@@I ", "@@F "

OUTPUT_ARGS = (
    "--no-quiet",
    "--newline",
    "--progress",
    "--progress-delta",
    "0.2",
    "--progress-template",
    f"download:{_PROGRESS}[%(info.format_id)j,%(progress.downloaded_bytes)j,"
    "%(progress.total_bytes)j,%(progress.total_bytes_estimate)j,"
    "%(progress.speed)j,%(progress.eta)j]",
    "--progress-template",
    f"postprocess:{_STEP}[%(progress.status)j,%(progress.postprocessor)j]",
    "--print",
    f"before_dl:{_PLAN}[%(format_id)j,"
    "%(requested_formats.:.{format_id,filesize,filesize_approx,tbr})j,%(title)j,"
    "%(section_start)j,%(section_end)j,%(filesize)j]",
    "--print",
    f"after_move:{_FILE}[%(filepath)j]",
)

_FFMPEG_TIME = re.compile(r"(?:frame|size)=.*\btime=(\d+):(\d\d):(\d\d(?:\.\d+)?)")

_GAVE_UP = re.compile(r"\[download\] Got error: (.+?)\.? Giving up after")

_STEP_LABELS = {
    "Merger": "Merging video and audio",
    "ExtractAudio": "Converting audio",
    "VideoRemuxer": "Changing container",
    "Metadata": "Adding metadata",
    "EmbedThumbnail": "Adding thumbnail",
    "ThumbnailsConvertor": "Adding thumbnail",
    "EmbedSubtitle": "Adding subtitles",
    "ModifyChapters": "Removing sponsors",
    "MoveFiles": "Finishing",
}


def _load(payload: str) -> list:
    # yt-dlp writes NA for missing fields, which is not JSON.
    value = json.loads(re.sub(r"(?<=[\[,])NA(?=[,\]])", "null", payload))
    if not isinstance(value, list):
        raise ValueError("list expected")
    return value


@dataclass
class ProgressTracker:
    """Merges the tracks of a download into a single, ever-growing progress value."""

    fraction: float = 0.0
    speed: float | None = None
    eta: float | None = None
    step: str = ""
    filepath: str = ""
    title: str = ""
    error: str = ""
    refusal: str = ""  # why a piece of the file could not be fetched, after all the tries
    _weights: dict[str, float] = field(default_factory=dict)
    _sizes: dict[str, float] = field(default_factory=dict)  # only the exact ones
    _clip_length: float = 0.0

    @property
    def clip_out_of_range(self) -> bool:
        """yt-dlp moves the end back to the end of the video, here before the start."""
        return self._clip_length < 0

    def feed(self, line: str) -> bool:
        """Consume a line; return False when it is an ordinary log line."""
        for prefix, handler in (
            (_PROGRESS, self._on_progress),
            (_STEP, self._on_step),
            (_PLAN, self._on_plan),
            (_FILE, self._on_file),
        ):
            if line.startswith(prefix):
                try:
                    handler(*_load(line[len(prefix) :]))
                except (ValueError, TypeError):
                    return False
                return True
        if match := _FFMPEG_TIME.match(line):
            # Clips are fetched by ffmpeg, which reports the position it has reached.
            position = int(match[1]) * 3600 + int(match[2]) * 60 + float(match[3])
            if self._clip_length > 0:
                self.fraction = max(self.fraction, min(position / self._clip_length, 1.0))
            return True
        if line.startswith("ERROR:"):
            self.error = line.removeprefix("ERROR:").strip()
            if self.clip_out_of_range:
                self.error = "The clip starts after the end of the video."
        elif match := _GAVE_UP.match(line):
            self.refusal = match[1]
        elif "does not pass filter (!is_live)" in line:
            self.error = "live stream in progress"
        return False

    def _on_plan(
        self,
        format_id: str | None,
        tracks: list[dict] | None,
        title: str | None = None,
        clip_start: float | None = None,
        clip_end: float | None = None,
        size: float | None = None,
    ) -> None:
        self.title = title or ""
        if clip_start is not None and clip_end is not None:
            self._clip_length = clip_end - clip_start
        exact = {str(t.get("format_id")): t.get("filesize") for t in tracks or ()}
        self._sizes = {k: v for k, v in (exact or {str(format_id): size}).items() if v}
        if not tracks:
            self._weights = {str(format_id): 1.0}
            return
        sizes = [t.get("filesize") or t.get("filesize_approx") for t in tracks]
        rates = [t.get("tbr") for t in tracks]
        weights = next((w for w in (sizes, rates) if all(w)), [1.0] * len(tracks))
        total = sum(weights)
        self._weights = {
            str(t.get("format_id")): w / total for t, w in zip(tracks, weights, strict=True)
        }

    def _on_progress(self, format_id, downloaded, total, estimate, speed, eta) -> None:
        if format_id not in self._weights:  # subtitles, thumbnails
            return
        self.speed, self.eta, self.step = speed, eta, ""
        # While several pieces arrive together, yt-dlp's own estimate is far off.
        size = total or self._sizes.get(format_id) or estimate
        if not size or downloaded is None:
            return
        if speed and format_id in self._sizes:
            self.eta = max(size - downloaded, 0) / speed
        done = 0.0
        for track, weight in self._weights.items():
            if track == format_id:
                done += weight * min(downloaded / size, 1.0)
                break
            done += weight
        self.fraction = max(self.fraction, min(done, 1.0))

    def _on_step(self, status: str, name: str) -> None:
        if status == "started":
            self.step = _STEP_LABELS.get(name, "Processing")
            self.speed = self.eta = None

    def _on_file(self, path: str) -> None:
        self.filepath = path
        self.fraction = 1.0
