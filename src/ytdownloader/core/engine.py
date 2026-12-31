"""Installation et mise à jour des outils externes : yt-dlp, ffmpeg et deno.

YouTube change souvent : yt-dlp doit pouvoir évoluer sans republier l'application. Chaque outil
est donc téléchargé depuis ses releases GitHub officielles, contrôlé par SHA-256, puis installé
dans un dossier versionné. Un téléchargement en cours garde ainsi l'ancienne version.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import ssl
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import certifi

UPDATE_INTERVAL = 24 * 3600
_USER_AGENT = "Mozilla/5.0 (compatible; desktop-app)"

# (nom de l'outil, octets reçus, octets attendus)
ProgressCallback = Callable[[str, int, int], None]


class EngineError(RuntimeError):
    pass


@dataclass(frozen=True)
class Tool:
    name: str
    base_url: str
    archive: str
    checksums: str
    executables: tuple[str, ...]  # la première est l'exécutable principal
    only_executables: bool = False


@dataclass(frozen=True)
class EnginePaths:
    ytdlp: Path
    ffmpeg_dir: Path
    deno: Path

    def base_command(self) -> list[str]:
        """Options communes : configuration isolée de celle de l'utilisateur."""
        return [
            str(self.ytdlp),
            "--ignore-config",
            *("--color", "never"),
            *("--encoding", "utf-8"),
            *("--ffmpeg-location", str(self.ffmpeg_dir)),
            *("--js-runtimes", f"deno:{self.deno}"),
        ]


def tools_for(system: str, machine: str, nightly: bool = False) -> dict[str, Tool]:
    arm = machine.lower() in ("aarch64", "arm64")
    windows = system == "Windows"
    if system not in ("Windows", "Linux"):
        raise EngineError(f"Système non pris en charge : {system}")
    if not arm and machine.lower() not in ("x86_64", "amd64"):
        raise EngineError(f"Processeur non pris en charge : {machine}")
    if windows:  # Windows sur ARM exécute les binaires x64
        ytdlp, ytdlp_exe, ffmpeg, deno = "yt-dlp_win", "yt-dlp.exe", "win64-gpl.zip", "x86_64-pc"
    elif arm:
        ytdlp = ytdlp_exe = "yt-dlp_linux_aarch64"
        ffmpeg, deno = "linuxarm64-gpl.tar.xz", "aarch64-unknown"
    else:
        ytdlp = ytdlp_exe = "yt-dlp_linux"
        ffmpeg, deno = "linux64-gpl.tar.xz", "x86_64-unknown"
    suffix = ".exe" if windows else ""
    deno_archive = f"deno-{deno}-{'windows-msvc' if windows else 'linux-gnu'}.zip"
    channel = "yt-dlp-nightly-builds" if nightly else "yt-dlp"
    github = "https://github.com"
    return {
        "yt-dlp": Tool(
            "yt-dlp",
            f"{github}/yt-dlp/{channel}/releases/latest/download",
            f"{ytdlp}.zip",
            "SHA2-256SUMS",
            (ytdlp_exe,),
        ),
        "ffmpeg": Tool(
            "ffmpeg",
            f"{github}/yt-dlp/FFmpeg-Builds/releases/download/latest",
            f"ffmpeg-master-latest-{ffmpeg}",
            "checksums.sha256",
            (f"ffmpeg{suffix}", f"ffprobe{suffix}"),
            only_executables=True,
        ),
        "deno": Tool(
            "deno",
            f"{github}/denoland/deno/releases/latest/download",
            deno_archive,
            f"{deno_archive}.sha256sum",
            (f"deno{suffix}",),
        ),
    }


def parse_checksum(text: str, filename: str) -> str:
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == filename:
            return parts[0].lower()
    # Deno publie sous Windows la sortie de Get-FileHash, propre à un seul fichier.
    digests = re.findall(r"\b[0-9a-fA-F]{64}\b", text)
    if len(digests) == 1:
        return digests[0].lower()
    raise EngineError(f"Empreinte SHA-256 introuvable pour {filename}")


class Engine:
    def __init__(self, root: Path, nightly: bool = False, tools: dict[str, Tool] | None = None):
        self.root = root
        self.tools = tools or tools_for(platform.system(), platform.machine(), nightly)
        self._manifest_path = root / "manifest.json"

    # --- État -------------------------------------------------------------------------------

    def _manifest(self) -> dict[str, dict]:
        try:
            data = json.loads(self._manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _executable(self, name: str) -> Path | None:
        entry = self._manifest().get(name) or {}
        path = self.root / entry.get("executable", "")
        return path if path.is_file() else None

    def _system_ffmpeg(self) -> Path | None:
        ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
        if ffmpeg and ffprobe and Path(ffmpeg).parent == Path(ffprobe).parent:
            return Path(ffmpeg).parent
        return None

    def missing(self) -> list[str]:
        return [
            name
            for name in self.tools
            if not self._executable(name) and not (name == "ffmpeg" and self._system_ffmpeg())
        ]

    def paths(self) -> EnginePaths:
        ytdlp, ffmpeg, deno = (self._executable(n) for n in ("yt-dlp", "ffmpeg", "deno"))
        ffmpeg_dir = ffmpeg.parent if ffmpeg else self._system_ffmpeg()
        if not (ytdlp and ffmpeg_dir and deno):
            raise EngineError("Les outils ne sont pas installés.")
        return EnginePaths(ytdlp, ffmpeg_dir, deno)

    def update_due(self) -> bool:
        checked = (self._manifest().get("yt-dlp") or {}).get("checked", 0)
        return not 0 <= time.time() - checked < UPDATE_INTERVAL

    # --- Installation -----------------------------------------------------------------------

    def install(self, names: list[str], progress: ProgressCallback) -> list[str]:
        """Installe ou met à jour ; renvoie les outils dont la version a changé."""
        return [name for name in names if self._install(self.tools[name], progress)]

    def installed(self) -> list[str]:
        """Outils gérés par l'application (un ffmpeg système est laissé au système)."""
        return [name for name in self.tools if self._executable(name)]

    def _install(self, tool: Tool, progress: ProgressCallback) -> bool:
        checksums = self._read(f"{tool.base_url}/{tool.checksums}").decode("utf-8", "replace")
        digest = parse_checksum(checksums, tool.archive)
        current = self._manifest().get(tool.name) or {}
        if current.get("sha256") == digest and self._executable(tool.name):
            self._record(tool.name, {**current, "checked": time.time()})
            return False
        self.root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.root, prefix="tmp-") as temporary:
            archive = Path(temporary) / tool.archive
            self._download(f"{tool.base_url}/{tool.archive}", archive, digest, tool.name, progress)
            unpacked = Path(temporary) / "unpacked"
            _extract(archive, unpacked, tool)
            main = _locate(unpacked, tool)
            target = self.root / f"{tool.name}-{digest[:12]}"
            if target.exists():
                shutil.rmtree(target)
            unpacked.rename(target)
        executable = (target / main).relative_to(self.root).as_posix()
        self._record(
            tool.name, {"sha256": digest, "executable": executable, "checked": time.time()}
        )
        return True

    def _record(self, name: str, entry: dict) -> None:
        temporary = self._manifest_path.with_suffix(".tmp")
        temporary.write_text(json.dumps({**self._manifest(), name: entry}, indent=2), "utf-8")
        temporary.replace(self._manifest_path)

    def remove_stale(self) -> None:
        """Supprime les anciennes versions ; à n'appeler qu'au démarrage."""
        used = {Path(e["executable"]).parts[0] for e in self._manifest().values()}
        for name in self.tools:
            for folder in self.root.glob(f"{name}-*"):
                if folder.is_dir() and folder.name not in used:
                    shutil.rmtree(folder, ignore_errors=True)

    # --- Réseau -----------------------------------------------------------------------------

    @staticmethod
    def _open(url: str):
        return open_url(url)

    def _read(self, url: str) -> bytes:
        try:
            with self._open(url) as response:
                return response.read(1 << 20)
        except OSError as error:
            raise EngineError(f"Téléchargement impossible : {error}") from error

    def _download(
        self, url: str, target: Path, digest: str, name: str, progress: ProgressCallback
    ) -> None:
        sha = hashlib.sha256()
        try:
            with self._open(url) as response, target.open("wb") as output:
                total = int(response.headers.get("Content-Length") or 0)
                received = 0
                while chunk := response.read(1 << 18):
                    output.write(chunk)
                    sha.update(chunk)
                    received += len(chunk)
                    progress(name, received, total)
        except OSError as error:
            raise EngineError(f"Téléchargement de {name} impossible : {error}") from error
        if sha.hexdigest() != digest:
            raise EngineError(f"{name} : empreinte SHA-256 incorrecte, fichier rejeté. Réessaie.")


def _extract(archive: Path, target: Path, tool: Tool) -> None:
    def wanted(name: str) -> bool:
        return not tool.only_executables or PurePosixPath(name).name in tool.executables

    target.mkdir()
    try:
        if archive.suffix == ".zip":
            with zipfile.ZipFile(archive) as bundle:
                bundle.extractall(target, [n for n in bundle.namelist() if wanted(n)])
        else:
            with tarfile.open(archive) as bundle:
                members = [m for m in bundle.getmembers() if wanted(m.name)]
                bundle.extractall(target, members, filter="data")
    except (OSError, zipfile.BadZipFile, tarfile.TarError) as error:
        raise EngineError(f"Archive de {tool.name} illisible : {error}") from error


def _locate(folder: Path, tool: Tool) -> Path:
    found = []
    for executable in tool.executables:
        match = next((p for p in folder.rglob(executable) if p.is_file()), None)
        if match is None:
            raise EngineError(f"{executable} est absent de l'archive de {tool.name}")
        match.chmod(0o755)
        found.append(match.relative_to(folder))
    return found[0]


def open_url(url: str, timeout: float = 30):
    if not url.startswith(("https://", "http://")):
        raise EngineError(f"Adresse refusée : {url}")
    # certifi complète les certificats du système, introuvables dans l'application empaquetée
    # sur certaines distributions Linux.
    context = ssl.create_default_context()
    context.load_verify_locations(certifi.where())
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    return urllib.request.urlopen(request, timeout=timeout, context=context)


def child_environment() -> dict[str, str]:
    """Environnement des processus enfants, sans les bibliothèques embarquées par PyInstaller."""
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        original = env.pop("LD_LIBRARY_PATH_ORIG", None)
        env.pop("LD_LIBRARY_PATH", None)
        if original:
            env["LD_LIBRARY_PATH"] = original
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env
