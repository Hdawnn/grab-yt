"""Finds, downloads and installs new versions of the app itself.

Each release carries a `latest.json` file with its version and the SHA-256 of its files. It is
published last, so an update is never offered before its files are there.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .engine import EngineError, child_environment, download, read_url

# The variable lets the release checks try a whole update against a local server.
RELEASES = os.environ.get("GRAB_YT_RELEASES") or "https://github.com/Hdawnn/grab-yt/releases"
WINDOWS_FILE = "grab-yt-windows-x64-setup.exe"
LINUX_FILE = "grab-yt-linux-x64.tar.gz"
LINUX_FOLDER = Path(".local/opt/ytdownloader")  # where install.sh puts the app

# Waits for the app to close, installs the new version, then opens whichever version is there.
_LINUX_SCRIPT = """
tries=0
while kill -0 "$1" 2>/dev/null && [ "$tries" -lt 150 ]; do sleep 0.2; tries=$((tries + 1)); done
sh "$2/install.sh"
exec "$3"
"""


@dataclass(frozen=True)
class Update:
    version: str
    url: str = ""  # empty when this copy of the app cannot replace itself
    sha256: str = ""


def updatable_file() -> str | None:
    """Release file that updates this copy: empty for a portable one, None from source."""
    if not getattr(sys, "frozen", False):
        return None
    folder = Path(sys.executable).resolve().parent
    if sys.platform == "win32":
        return WINDOWS_FILE if (folder / "unins000.exe").is_file() else ""
    return LINUX_FILE if folder == (Path.home() / LINUX_FOLDER).resolve() else ""


def find_update(current: str, file: str) -> Update | None:
    """Return the latest version when it is newer than `current`."""
    try:
        data = json.loads(read_url(f"{RELEASES}/latest/download/latest.json"))
        version, files = str(data["version"]), dict(data["files"])
    except (ValueError, TypeError, KeyError) as error:
        raise EngineError(f"Unreadable release information: {error}") from error
    if not re.fullmatch(r"\d+(\.\d+)*", version) or _numbers(version) <= _numbers(current):
        return None
    if not file:
        return Update(version)
    digest = str(files.get(file, "")).lower()
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise EngineError(f"No SHA-256 checksum found for {file}")
    return Update(version, f"{RELEASES}/download/v{version}/{file}", digest)


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def fetch_update(update: Update, folder: Path, progress: Callable[[int, int], None]) -> Path:
    """Download and check the new version; return what `install_update` needs."""
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / update.url.rsplit("/", 1)[-1]
    download(update.url, target, update.sha256, "the update", lambda _, *size: progress(*size))
    if target.suffix != ".gz":
        return target
    unpacked = folder / "new"
    try:
        with tarfile.open(target) as bundle:
            bundle.extractall(unpacked, filter="data")
    except tarfile.TarError as error:
        raise EngineError(f"Unreadable update: {error}") from error
    target.unlink()
    return unpacked


def install_update(path: Path, process: int, executable: Path) -> None:
    """Start the installation in the background: it begins once `process` has ended."""
    if sys.platform == "win32":
        # Otherwise the installer would inherit the library folder that it has to replace.
        ctypes.windll.kernel32.SetDllDirectoryW(None)
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        command = [str(path), "/SILENT", "/NORESTART", f"/WAITPID={process}"]
        options = {"creationflags": flags}
    else:
        command = ["sh", "-c", _LINUX_SCRIPT, "update", str(process), str(path), str(executable)]
        options = {"start_new_session": True}
    subprocess.Popen(
        command,
        cwd=path.parent if sys.platform == "win32" else Path.home(),
        env=child_environment(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **options,
    )
