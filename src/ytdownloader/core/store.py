"""What the app remembers between two sessions: unfinished downloads and past files."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from .jsonfile import read_json, write_json
from .options import DownloadOptions, Kind

HISTORY_LIMIT = 5000

# Identifies a download: same video, same options, same folder.
Key = tuple[str, DownloadOptions, Path]


@dataclass(frozen=True)
class JobRecord:
    """An unfinished download, as saved on disk."""

    url: str
    title: str
    options: DownloadOptions
    destination: Path
    token: str  # names the folder that holds its partial files
    state: str  # "pending", "cancelled" or "failed"
    message: str = ""
    fraction: float = 0.0
    index: int | None = None
    total: int = 0
    unchecked: bool = False  # the link may turn out to be a list
    author: str = ""
    duration: float | None = None
    thumbnail: str = ""

    def to_dict(self) -> dict:
        return {**asdict(self), "destination": str(self.destination)}

    @classmethod
    def from_dict(cls, data: dict) -> JobRecord:
        """Raise ValueError, TypeError or KeyError when the entry is not usable."""
        options = dict(data["options"])
        options["kind"] = Kind(options["kind"])
        options["subtitles"] = tuple(options["subtitles"])
        options["clip"] = tuple(options["clip"]) if options["clip"] else None
        record = cls(
            **{
                **data,
                "options": DownloadOptions(**options),
                "destination": Path(data["destination"]),
            }
        )
        # The token ends up in a path that gets deleted: accept nothing but our own format.
        if not re.fullmatch(r"[0-9a-f]{12}", record.token):
            raise ValueError("invalid token")
        if not record.url.startswith(("https://", "http://")):
            raise ValueError("invalid URL")
        if record.state not in ("pending", "cancelled", "failed"):
            raise ValueError("invalid state")
        if not isinstance(record.duration, int | float | None):
            raise ValueError("invalid duration")
        return record


def load_queue(path: Path) -> list[JobRecord]:
    records = []
    for entry in read_json(path, []):
        try:
            records.append(JobRecord.from_dict(entry))
        except (ValueError, TypeError, KeyError, AttributeError):
            continue  # one damaged entry must not lose the others
    return records


def save_queue(path: Path, records: list[JobRecord]) -> None:
    write_json(path, [record.to_dict() for record in records])


class History:
    """Remembers where each finished download was saved, to avoid fetching it twice."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._files: dict[str, str] = {
            key: value for key, value in read_json(path, {}).items() if isinstance(value, str)
        }

    def find(self, key: Key) -> Path | None:
        """Return the file, provided that it is still there."""
        saved = self._files.get(self._encode(key))
        return Path(saved) if saved and Path(saved).is_file() else None

    def add(self, key: Key, path: Path) -> None:
        encoded = self._encode(key)
        self._files.pop(encoded, None)  # move it to the most recent end
        self._files[encoded] = str(path)
        for oldest in list(self._files)[:-HISTORY_LIMIT]:
            del self._files[oldest]
        write_json(self._path, self._files)

    @staticmethod
    def _encode(key: Key) -> str:
        url, options, destination = key
        return json.dumps([url, asdict(options), str(destination)], sort_keys=True)
