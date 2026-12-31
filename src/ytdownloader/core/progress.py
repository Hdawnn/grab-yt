"""Lecture de la sortie de yt-dlp, rendue analysable par des gabarits dédiés."""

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
    "%(requested_formats.:.{format_id,filesize,filesize_approx,tbr})j]",
    "--print",
    f"after_move:{_FILE}[%(filepath)j]",
)

_STEP_LABELS = {
    "Merger": "Fusion vidéo + audio",
    "ExtractAudio": "Conversion audio",
    "VideoRemuxer": "Changement de conteneur",
    "Metadata": "Métadonnées",
    "EmbedThumbnail": "Miniature",
    "ThumbnailsConvertor": "Miniature",
    "EmbedSubtitle": "Sous-titres",
    "ModifyChapters": "Retrait des sponsors",
    "MoveFiles": "Finalisation",
}


def _load(payload: str) -> list:
    # yt-dlp écrit NA pour les champs absents, ce qui n'est pas du JSON.
    value = json.loads(re.sub(r"(?<=[\[,])NA(?=[,\]])", "null", payload))
    if not isinstance(value, list):
        raise ValueError("liste attendue")
    return value


@dataclass
class ProgressTracker:
    """Agrège les pistes d'un téléchargement en un avancement unique et croissant."""

    fraction: float = 0.0
    speed: float | None = None
    eta: float | None = None
    step: str = ""
    filepath: str = ""
    error: str = ""
    _weights: dict[str, float] = field(default_factory=dict)

    def feed(self, line: str) -> bool:
        """Consomme une ligne ; renvoie False si c'est une ligne de journal ordinaire."""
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
        if line.startswith("ERROR:"):
            self.error = line.removeprefix("ERROR:").strip()
        return False

    def _on_plan(self, format_id: str | None, tracks: list[dict] | None) -> None:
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
        if format_id not in self._weights:  # sous-titres, miniatures
            return
        self.speed, self.eta, self.step = speed, eta, ""
        size = total or estimate
        if not size or downloaded is None:
            return
        done = 0.0
        for track, weight in self._weights.items():
            if track == format_id:
                done += weight * min(downloaded / size, 1.0)
                break
            done += weight
        self.fraction = max(self.fraction, min(done, 1.0))

    def _on_step(self, status: str, name: str) -> None:
        if status == "started":
            self.step = _STEP_LABELS.get(name, "Traitement")
            self.speed = self.eta = None

    def _on_file(self, path: str) -> None:
        self.filepath = path
        self.fraction = 1.0
