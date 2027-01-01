"""Clear error messages that say what to do next."""

from __future__ import annotations

import re

_REFUSED = (
    "The site refused this download, even with up-to-date tools. Daily yt-dlp builds, in Settings, "
    "get fixes sooner."
)
_RULES: tuple[tuple[str, str], ...] = (
    (
        r"not a bot|HTTP Error 429|Too Many Requests",
        "YouTube is limiting your connection. Wait a little, or pick your browser in "
        "Settings > Browser cookies.",
    ),
    (
        r"confirm your age|age.restricted|inappropriate for some users",
        "Age-restricted video: pick a signed-in browser in Settings > Browser cookies.",
    ),
    (
        r"members.only|join this channel",
        "Members-only video: pick a signed-in browser in Settings > Browser cookies.",
    ),
    (r"private video|video is private", "Private video: your account needs access to it."),
    (r"live stream in progress", "Live stream in progress: try again once it has ended."),
    (r"\bDRM\b", "DRM-protected content cannot be downloaded."),
    (
        r"not (made this video )?available in your country|geo.?restrict",
        "This video is not available in your country.",
    ),
    (r"premieres in|live event will begin", "This broadcast has not started yet."),
    (
        r"could not (find|copy).*cookies|failed to decrypt|cookies? database",
        "Cookies could not be read: close the browser, or use Firefox or a cookies file.",
    ),
    (r"No space left|not enough space|Errno 28", "Not enough disk space."),
    (r"Permission denied|Errno 13", "The destination folder is not writable."),
    (r"Unsupported URL|is not a valid URL", "This link is not supported."),
    (
        r"video (is )?(unavailable|not available|has been removed)|no longer available"
        r"|HTTP Error 404",
        "Video not found or removed.",
    ),
    (
        r"Failed to resolve|name resolution|getaddrinfo|Network is unreachable|timed out"
        r"|Connection (refused|reset)",
        "Connection failed: check your Internet access.",
    ),
    (
        # yt-dlp asks for its latest version when a site answers in a way it does not know.
        r"Requested format is not available|nsig|signature extraction|HTTP Error 403"
        r"|needs to be reloaded|on the latest version",
        _REFUSED,
    ),
)


def may_be_outdated(raw: str) -> bool:
    """Tell whether a newer yt-dlp could make this failure go away."""
    return explain(raw) == _REFUSED


def explain(raw: str) -> str:
    for pattern, message in _RULES:
        if re.search(pattern, raw, re.IGNORECASE):
            return message
    first_line = re.sub(r"^\[[^\]]+\]\s*", "", raw.strip().split("\n")[0])
    return first_line[:200] or "Unexpected failure. See the details."
