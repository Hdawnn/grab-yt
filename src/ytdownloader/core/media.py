"""Input parsing and interpretation of the metadata returned by yt-dlp."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlencode, urlsplit

from .engine import EngineError, read_url
from .formats import Tracks, read_tracks

SEARCH_RESULTS = 15
_BARE_YOUTUBE = re.compile(r"(www\.|m\.|music\.)?(youtube\.com|youtu\.be)/\S", re.IGNORECASE)
_LINK = re.compile(rf"https?://\S|{_BARE_YOUTUBE.pattern}", re.IGNORECASE)
CHANNEL_PREVIEW = 100  # YouTube serves channels 30 videos at a time, so a full listing is slow


@dataclass(frozen=True)
class Query:
    """What the user typed, turned into something yt-dlp understands."""

    url: str
    is_video: bool = False  # certain to be one video: it can be downloaded without a lookup
    playlist_url: str = ""  # set for a playlist, or for a video opened from one
    is_channel: bool = False


@dataclass(frozen=True)
class Media:
    url: str
    title: str
    author: str = ""
    duration: float | None = None
    thumbnail: str = ""  # large picture, known once the video was looked up
    tracks: Tracks = ()  # same

    @property
    def preview(self) -> str:
        """Small picture; for YouTube the link alone is enough to find it."""
        video_id = _youtube_video_id(self.url)
        if video_id:
            return f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"
        return self.thumbnail


@dataclass(frozen=True)
class Collection:
    title: str
    entries: tuple[Media, ...]
    is_search: bool = False


def parse_query(text: str) -> Query:
    """Accept a URL (scheme optional) or words to search for on YouTube."""
    text = text.strip()
    if not text:
        raise ValueError("Paste a link or type a search.")
    if _BARE_YOUTUBE.match(text):
        text = f"https://{text}"
    if not re.match(r"^https?://\S+$", text, re.IGNORECASE):
        if "://" in text:
            raise ValueError("Only http and https links are supported.")
        return Query(f"ytsearch{SEARCH_RESULTS}:{text}")
    if video_id := _youtube_video_id(text):
        in_playlist = "list" in parse_qs(urlsplit(text).query)
        url = f"https://www.youtube.com/watch?v={video_id}"
        return Query(url, is_video=True, playlist_url=text if in_playlist else "")
    if re.match(r"^https?://(www\.|m\.|music\.)?youtube\.com/playlist\?", text):
        return Query(text, playlist_url=text)
    # A channel root lists tabs rather than videos, so target its videos directly.
    channel = re.match(
        r"^(https?://(?:www\.|m\.)?youtube\.com/(?:@[^/?#]+|(?:channel|c|user)/[^/?#]+))"
        r"(?:/(videos|shorts|streams))?/?$",
        text,
    )
    if channel:
        return Query(f"{channel[1]}/{channel[2] or 'videos'}", is_channel=True)
    return Query(text)


def parse_queries(text: str) -> list[Query]:
    """Accept one link, one search, or a text containing several links."""
    links = [token.rstrip(",;") for token in text.split() if _LINK.match(token)]
    if not links:
        return [parse_query(text)]
    return list(dict.fromkeys(parse_query(link) for link in links))


def is_youtube_link(text: str) -> bool:
    """Tell whether the whole text is the address of a YouTube video, playlist or channel."""
    if len(text) > 500 or not _BARE_YOUTUBE.match(re.sub(r"^https?://", "", text, flags=re.I)):
        return False
    try:
        query = parse_query(text)
    except ValueError:
        return False
    return query.is_video or query.is_channel or bool(query.playlist_url)


def inserted_link(before: str, after: str) -> str:
    """Return the link that was pasted somewhere inside `before`, if that is what happened."""
    length = len(after) - len(before)
    for start in range(len(before) + 1) if length > 0 else ():
        end = start + length
        if after[:start] + after[end:] == before and _LINK.match(after[start:end]):
            return after[start:end].strip()
    return ""


def _youtube_video_id(url: str) -> str:
    parts = urlsplit(url)
    host = re.sub(r"^(www|m|music)\.", "", parts.hostname or "")
    candidate = ""
    if host == "youtu.be":
        candidate = parts.path.strip("/")
    elif host == "youtube.com" and parts.path == "/watch":
        candidate = parse_qs(parts.query).get("v", [""])[0]
    elif host == "youtube.com" and (short := re.match(r"^/(?:shorts|live)/([^/]+)", parts.path)):
        candidate = short[1]
    return candidate if re.fullmatch(r"[\w-]{11}", candidate) else ""


def quick_details(url: str) -> Media:
    """Title and channel of a YouTube video, from a service that answers at once."""
    try:
        data = json.loads(read_url(f"https://www.youtube.com/oembed?{urlencode({'url': url})}"))
        return Media(url, str(data["title"]), str(data.get("author_name") or ""))
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        raise EngineError(f"No details: {error}") from error


def parse_result(data: dict) -> Media | Collection:
    if "entries" not in data:
        return _media(data)
    entries = tuple(_media(e) for e in data["entries"] or () if e and _is_downloadable(e))
    if not entries:
        raise ValueError("No videos found.")
    is_search = str(data.get("extractor_key", "")).endswith("Search")
    title = data.get("title") or "Playlist"
    return Collection(f"Results for “{title}”" if is_search else title, entries, is_search)


def _is_downloadable(entry: dict) -> bool:
    if entry.get("ie_key") == "YoutubeTab" or "entries" in entry:
        return False
    return bool(entry.get("webpage_url") or entry.get("url")) and entry.get("title") not in (
        "[Private video]",
        "[Deleted video]",
    )


def _media(data: dict) -> Media:
    return Media(
        url=data.get("webpage_url") or data.get("original_url") or data.get("url") or "",
        title=data.get("title") or data.get("id") or "Untitled",
        author=data.get("channel") or data.get("uploader") or "",
        duration=data.get("duration"),
        thumbnail=_thumbnail(data),
        tracks=read_tracks(data.get("formats") or ()),
    )


def _thumbnail(data: dict) -> str:
    """Prefer the smallest picture that stays sharp in the preview."""
    sized = [t for t in data.get("thumbnails") or () if t.get("url") and t.get("width")]
    large = [t for t in sized if t["width"] >= 640]
    if large:
        return min(large, key=lambda t: t["width"])["url"]
    largest = max(sized, key=lambda t: t["width"], default={})
    return data.get("thumbnail") or largest.get("url") or ""


def format_duration(seconds: float | None) -> str:
    if seconds is None:
        return ""
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def format_size(value: float) -> str:
    for unit in ("B", "KB", "MB"):
        if value < 1024:
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def format_estimate(size: float) -> str:
    """Rounded size, for a file that is not there yet."""
    if not size:
        return ""
    number, unit = format_size(size).split()
    return f"~{float(number):.0f} {unit}" if float(number) >= 10 else f"~{number} {unit}"
