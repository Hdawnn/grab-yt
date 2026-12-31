"""Préférences persistées en JSON."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

BROWSERS = ("firefox", "chrome", "chromium", "edge", "brave", "opera", "vivaldi")


@dataclass
class Settings:
    destination: str = ""
    parallel_downloads: int = 3
    rate_limit_kib: int = 0
    cookies_browser: str = ""
    cookies_file: str = ""
    subtitle_languages: str = "fr, en"
    auto_subtitles: bool = False
    nightly_engine: bool = False
    kind: str = "video"
    video_format: str = "mp4"
    audio_format: str = "mp3"
    embed_metadata: bool = True
    subtitles: bool = False
    skip_sponsors: bool = False

    @classmethod
    def load(cls, path: Path) -> Settings:
        """Un fichier absent, corrompu ou d'une autre version ne bloque jamais le démarrage."""
        settings = cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return settings
        if isinstance(data, dict):
            for item in fields(cls):
                if type(data.get(item.name)) is type(getattr(settings, item.name)):
                    setattr(settings, item.name, data[item.name])
        settings.parallel_downloads = min(max(settings.parallel_downloads, 1), 8)
        settings.rate_limit_kib = max(settings.rate_limit_kib, 0)
        return settings

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        temporary.replace(path)

    @property
    def subtitle_codes(self) -> tuple[str, ...]:
        codes = (c.strip() for c in self.subtitle_languages.split(","))
        return tuple(c for c in codes if c)
