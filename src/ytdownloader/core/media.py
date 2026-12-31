"""Interprétation des métadonnées renvoyées par yt-dlp."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from .options import VIDEO_HEIGHTS

SEARCH_RESULTS = 15


@dataclass(frozen=True)
class Media:
    url: str
    title: str
    author: str = ""
    duration: float | None = None
    thumbnail: str = ""
    qualities: tuple[tuple[str, int], ...] = ()  # (libellé, hauteur réelle), décroissant
    is_live: bool = False


@dataclass(frozen=True)
class Collection:
    title: str
    entries: tuple[Media, ...]
    is_search: bool = False


def normalize_query(text: str) -> str:
    """Accepte une URL (schéma facultatif) ou des mots à rechercher sur YouTube."""
    text = text.strip()
    if not text:
        raise ValueError("Colle un lien ou saisis une recherche.")
    if re.match(r"^(www\.|m\.|music\.)?(youtube\.com|youtu\.be)/", text, re.IGNORECASE):
        text = f"https://{text}"
    if not re.match(r"^https?://\S+$", text, re.IGNORECASE):
        if "://" in text:
            raise ValueError("Seules les adresses http et https sont acceptées.")
        return f"ytsearch{SEARCH_RESULTS}:{text}"
    # La racine d'une chaîne liste des onglets ; on vise directement ses vidéos.
    channel = re.match(
        r"^(https?://(?:www\.|m\.)?youtube\.com/(?:@[^/?#]+|(?:channel|c|user)/[^/?#]+))/?$", text
    )
    return f"{channel[1]}/videos" if channel else text


def is_video_inside_playlist(url: str) -> bool:
    query = parse_qs(urlsplit(url).query)
    host = urlsplit(url).hostname or ""
    has_video = "v" in query or host == "youtu.be"
    return has_video and "list" in query


def parse(data: dict) -> Media | Collection:
    if "entries" not in data:
        return _media(data)
    entries = tuple(_media(e) for e in data["entries"] or () if e and _is_downloadable(e))
    if not entries:
        raise ValueError("Aucune vidéo trouvée.")
    is_search = str(data.get("extractor_key", "")).endswith("Search")
    title = data.get("title") or "Playlist"
    return Collection(f"Résultats pour « {title} »" if is_search else title, entries, is_search)


def _is_downloadable(entry: dict) -> bool:
    if entry.get("ie_key") == "YoutubeTab" or "entries" in entry:
        return False
    return bool(entry.get("webpage_url") or entry.get("url")) and entry.get("title") not in (
        "[Private video]",
        "[Deleted video]",
    )


def _media(data: dict) -> Media:
    thumbnails = data.get("thumbnails") or [{}]
    return Media(
        url=data.get("webpage_url") or data.get("original_url") or data.get("url") or "",
        title=data.get("title") or data.get("id") or "Sans titre",
        author=data.get("channel") or data.get("uploader") or "",
        duration=data.get("duration"),
        thumbnail=data.get("thumbnail") or thumbnails[-1].get("url") or "",
        qualities=_qualities(data.get("formats") or ()),
        is_live=bool(data.get("is_live")) or data.get("live_status") == "is_live",
    )


def _qualities(formats) -> tuple[tuple[str, int], ...]:
    """Regroupe les définitions réelles sous les paliers usuels (1920×800 → 1080p)."""
    tiers: dict[int, int] = {}
    for fmt in formats:
        width, height = fmt.get("width"), fmt.get("height")
        if not height or fmt.get("vcodec") == "none" or fmt.get("ext") == "mhtml":
            continue
        short, long = sorted((width or height, height))
        nominal = max(short, round(long * 9 / 16)) if width else height
        tier = min(VIDEO_HEIGHTS, key=lambda h: abs(h - nominal))
        # yt-dlp compare le plus petit côté : c'est lui qu'il faut transmettre.
        tiers[tier] = max(tiers.get(tier, 0), short)
    return tuple((f"{tier}p", tiers[tier]) for tier in sorted(tiers, reverse=True))


def format_duration(seconds: float | None) -> str:
    if seconds is None:
        return ""
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def format_size(value: float) -> str:
    for unit in ("o", "Ko", "Mo"):
        if value < 1024:
            return f"{value:.0f} {unit}" if unit == "o" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} Go"
