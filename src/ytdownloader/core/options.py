"""Traduction des choix de l'utilisateur en arguments yt-dlp."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class Kind(StrEnum):
    VIDEO = "video"
    AUDIO = "audio"


VIDEO_FORMATS = {
    "mp4": "MP4 (compatible partout)",
    "mkv": "MKV (qualité maximale)",
    "webm": "WebM (VP9/AV1 + Opus)",
}
AUDIO_FORMATS = {
    "mp3": "MP3 (compatible partout)",
    "m4a": "M4A / AAC",
    "opus": "Opus",
    "original": "Original (sans réencodage)",
    "flac": "FLAC",
    "wav": "WAV",
}
VIDEO_HEIGHTS = (4320, 2160, 1440, 1080, 720, 480, 360, 240, 144)
MP3_BITRATES = (320, 256, 192, 128)

# Conteneurs dans lesquels yt-dlp sait intégrer une miniature.
_THUMBNAIL_CONTAINERS = {"mp4", "mkv", "mp3", "m4a", "opus", "flac", "original"}


@dataclass(frozen=True)
class DownloadOptions:
    kind: Kind = Kind.VIDEO
    container: str = "mp4"
    quality: int | None = None  # hauteur max (vidéo) ou kbit/s (MP3) ; None = meilleure
    embed_metadata: bool = True
    subtitles: tuple[str, ...] = ()
    auto_subtitles: bool = False
    skip_sponsors: bool = False

    def __post_init__(self) -> None:
        allowed = VIDEO_FORMATS if self.kind is Kind.VIDEO else AUDIO_FORMATS
        if self.container not in allowed:
            raise ValueError(f"Format {self.container!r} invalide pour {self.kind}")

    @property
    def label(self) -> str:
        name = "Audio original" if self.container == "original" else self.container.upper()
        if self.quality is None:
            return name
        return f"{name} · {self.quality}{'p' if self.kind is Kind.VIDEO else ' kbit/s'}"


@dataclass(frozen=True)
class NetworkOptions:
    rate_limit_kib: int = 0  # 0 = illimité
    cookies_browser: str = ""
    cookies_file: str = ""

    def args(self) -> list[str]:
        args = ["--socket-timeout", "20", "--retries", "10", "--fragment-retries", "10"]
        if self.rate_limit_kib > 0:
            args += ["--limit-rate", f"{self.rate_limit_kib}K"]
        if self.cookies_file:
            args += ["--cookies", self.cookies_file]
        elif self.cookies_browser:
            args += ["--cookies-from-browser", self.cookies_browser]
        return args


def format_args(options: DownloadOptions) -> list[str]:
    args = _video_args(options) if options.kind is Kind.VIDEO else _audio_args(options)
    if options.embed_metadata:
        args += ["--embed-metadata", "--embed-chapters"]
        if options.container in _THUMBNAIL_CONTAINERS:
            args += ["--embed-thumbnail"]
    if options.skip_sponsors:
        args += ["--sponsorblock-remove", "sponsor,selfpromo,interaction"]
    return args


def _video_args(options: DownloadOptions) -> list[str]:
    # `lang` reste en tête : il protège la piste audio d'origine des doublages automatiques.
    resolution = f"res:{options.quality}" if options.quality else "res"
    if options.container == "mp4":
        # À définition égale, H.264 + AAC en SDR est lu par tous les appareils.
        args = ["-f", "bv*+ba/b", "-S", f"lang,{resolution},fps,+hdr,vcodec:h264,acodec:aac"]
        args += ["--merge-output-format", "mp4", "--remux-video", "mp4"]
    elif options.container == "webm":
        # MKV sert de repli quand la source ne propose aucune piste WebM.
        args = ["-f", "bv*[ext=webm]+ba[ext=webm]/b[ext=webm]/bv*+ba/b"]
        args += ["-S", f"lang,{resolution},fps", "--merge-output-format", "webm/mkv"]
    else:
        args = ["-f", "bv*+ba/b", "-S", f"lang,{resolution},fps"]
        args += ["--merge-output-format", "mkv", "--remux-video", "mkv"]
    if options.subtitles:
        args += ["--write-subs", "--embed-subs", "--sub-langs", ",".join(options.subtitles)]
        if options.auto_subtitles:
            args += ["--write-auto-subs"]
    return args


def _audio_args(options: DownloadOptions) -> list[str]:
    # Choisir une source déjà au bon codec évite un réencodage destructeur.
    source_codec = {"m4a": "lang,acodec:aac", "opus": "lang,acodec:opus"}
    target = "best" if options.container == "original" else options.container
    args = ["-f", "ba/b", "-S", source_codec.get(options.container, "lang")]
    args += ["--extract-audio", "--audio-format", target]
    if options.container == "mp3":
        args += ["--audio-quality", f"{options.quality}K" if options.quality else "0"]
    return args


def output_template(options: DownloadOptions, index: int | None = None, total: int = 0) -> str:
    """L'identifiant et la définition évitent que deux fichiers distincts se confondent."""
    prefix = f"{index:0{max(2, len(str(total)))}d} - " if index is not None else ""
    height = " (%(height)sp)" if options.kind is Kind.VIDEO else ""
    return f"{prefix}%(title).150B{height} [%(id)s].%(ext)s"


_RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", re.IGNORECASE)


def safe_folder_name(name: str) -> str:
    """Nom de dossier valide sous Windows comme sous Linux."""
    cleaned = re.sub(r'[<>:"/\\|?*%$\x00-\x1f]', "_", name).strip(" .")[:80].strip(" .")
    if not cleaned:
        return "Playlist"
    return f"_{cleaned}" if _RESERVED.match(cleaned) else cleaned


def download_command(
    url: str,
    options: DownloadOptions,
    network: NetworkOptions,
    destination: Path,
    temp_dir: Path,
    index: int | None = None,
    total: int = 0,
) -> list[str]:
    """Arguments d'un téléchargement unitaire (sans le chemin de l'exécutable)."""
    from .progress import OUTPUT_ARGS

    return [
        "--no-playlist",
        "--ignore-errors",  # un sous-titre indisponible ne doit pas annuler la vidéo
        "--concurrent-fragments",
        "4",
        *network.args(),
        *format_args(options),
        *("-P", f"home:{destination}", "-P", f"temp:{temp_dir}"),
        *("-o", output_template(options, index, total)),
        *OUTPUT_ARGS,
        "--",
        url,
    ]
