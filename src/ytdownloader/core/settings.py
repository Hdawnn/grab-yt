"""Preferences stored as JSON."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .jsonfile import read_json, write_json

BROWSERS = ("firefox", "chrome", "chromium", "edge", "brave", "opera", "vivaldi")
DEFAULT_COLOR = "#0b0b0c"


@dataclass
class Settings:
    destination: str = ""
    parallel_downloads: int = 3
    rate_limit_kib: int = 0
    split_downloads: bool = False
    cookies_browser: str = ""
    cookies_file: str = ""
    subtitle_languages: str = "en"
    auto_subtitles: bool = False
    nightly_engine: bool = False
    kind: str = "video"
    video_format: str = "mp4"
    audio_format: str = "mp3"
    video_quality: int = 0  # largest height wanted, 0 for the best
    audio_quality: int = 0  # MP3 bitrate, 0 for the best
    embed_metadata: bool = True
    subtitles: bool = False
    skip_sponsors: bool = False
    detailed_names: bool = False
    notify: bool = True
    detect_links: bool = True
    color: str = DEFAULT_COLOR  # of the window; the others are derived from it

    @classmethod
    def load(cls, path: Path) -> Settings:
        """A missing, corrupt or older file never prevents the app from starting."""
        settings = cls()
        data = read_json(path, {})
        for item in fields(cls):
            if type(data.get(item.name)) is type(getattr(settings, item.name)):
                setattr(settings, item.name, data[item.name])
        settings.parallel_downloads = min(max(settings.parallel_downloads, 1), 8)
        settings.rate_limit_kib = max(settings.rate_limit_kib, 0)
        if not re.fullmatch("#[0-9a-fA-F]{6}", settings.color):
            settings.color = DEFAULT_COLOR
        return settings

    def save(self, path: Path) -> None:
        write_json(path, asdict(self))

    @property
    def subtitle_codes(self) -> tuple[str, ...]:
        codes = (c.strip() for c in self.subtitle_languages.split(","))
        return tuple(c for c in codes if c)
