"""Decides how an interrupted YouTube download may go on.

When a file is fetched in pieces, yt-dlp appends each one to a `.part` file, then counts it in a
`.ytdl` file. Stopped in between, it would append the same piece twice and damage the video.
"""

from __future__ import annotations

import contextlib
from pathlib import Path

from .jsonfile import read_json

PIECE = 10 << 20  # the size yt-dlp asks YouTube for


def can_split(folder: Path) -> bool:
    """False when only a single connection can safely go on from the files in `folder`."""
    for unfinished in folder.glob("*.part-Frag*.part"):
        with contextlib.suppress(OSError):
            unfinished.unlink()
    return all(_ends_with_a_piece(part) for part in folder.glob("*.part"))


def _ends_with_a_piece(part: Path) -> bool:
    try:
        pieces = read_json(part.with_suffix(".ytdl"), {})["downloader"]["current_fragment"]["index"]
        return part.stat().st_size == pieces * PIECE
    except (OSError, KeyError, TypeError):
        return False
