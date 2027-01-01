import functools
import hashlib
import io
import json
import subprocess
import sys
import tarfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from ytdownloader.core import updates
from ytdownloader.core.engine import EngineError

ROOT = Path(__file__).parent.parent


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture
def site(tmp_path, monkeypatch):
    """A local copy of the releases page; returns a function that publishes a version."""
    folder = tmp_path / "site"
    (folder / "latest" / "download").mkdir(parents=True)
    handler = functools.partial(Quiet, directory=str(folder))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(updates, "RELEASES", f"http://127.0.0.1:{server.server_port}")

    def publish(version, name, content, digest=None):
        target = folder / "download" / f"v{version}" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        digest = digest or hashlib.sha256(content).hexdigest()
        latest = json.dumps({"version": version, "files": {name: digest}})
        (folder / "latest" / "download" / "latest.json").write_text(latest)

    yield publish
    server.shutdown()
    server.server_close()


def test_only_newer_versions_are_offered(site):
    site("1.10.0", updates.WINDOWS_FILE, b"setup")
    found = updates.find_update("1.9.2", updates.WINDOWS_FILE)
    assert found.version == "1.10.0"
    assert found.url.endswith(f"/download/v1.10.0/{updates.WINDOWS_FILE}")
    for current in ("1.10.0", "1.10.1", "2.0"):
        assert updates.find_update(current, updates.WINDOWS_FILE) is None
    assert updates.find_update("1.9.2", "") == updates.Update("1.10.0")  # portable copy


def test_release_without_its_files_is_not_offered(site):
    with pytest.raises(EngineError):  # published a minute ago: latest.json is not there yet
        updates.find_update("1.0", updates.LINUX_FILE)
    site("2.0", updates.WINDOWS_FILE, b"setup")
    with pytest.raises(EngineError, match="checksum"):
        updates.find_update("1.0", updates.LINUX_FILE)


@pytest.mark.parametrize("content", ["", "[]", '{"version": "2.0"}', '{"version":2,"files":3}'])
def test_damaged_release_information(monkeypatch, content):
    monkeypatch.setattr(updates, "read_url", lambda _: content.encode())
    with pytest.raises(EngineError, match="Unreadable"):
        updates.find_update("1.0", updates.WINDOWS_FILE)


def test_altered_file_is_rejected(site, tmp_path):
    site("2.0", updates.WINDOWS_FILE, b"setup", digest="0" * 64)
    update = updates.find_update("1.0", updates.WINDOWS_FILE)
    with pytest.raises(EngineError, match="checksum"):
        updates.fetch_update(update, tmp_path / "updates", lambda *_: None)


def test_windows_installer_is_downloaded(site, tmp_path):
    site("2.0", updates.WINDOWS_FILE, b"setup")
    (tmp_path / "updates").mkdir()
    (tmp_path / "updates" / "older.exe").write_text("")
    update, seen = updates.find_update("1.0", updates.WINDOWS_FILE), []
    path = updates.fetch_update(update, tmp_path / "updates", lambda *size: seen.append(size))
    assert path.read_bytes() == b"setup"
    assert [p.name for p in (tmp_path / "updates").iterdir()] == [updates.WINDOWS_FILE]
    assert seen[-1] == (5, 5)


def archive(version):
    """A tiny app that reports its version, packaged like the real one."""
    app = f'#!/bin/sh\necho "{version}" >> "$HOME/opened"\n'.encode()
    files = {
        "ytdownloader/ytdownloader": (app, 0o755),
        "ytdownloader/_internal/ytdownloader/assets/icon.png": (b"icon", 0o644),
        "install.sh": ((ROOT / "packaging" / "install.sh").read_bytes(), 0o755),
    }
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as bundle:
        for name, (content, mode) in files.items():
            member = tarfile.TarInfo(name)
            member.size, member.mode = len(content), mode
            bundle.addfile(member, io.BytesIO(content))
    return buffer.getvalue()


@pytest.mark.skipif(sys.platform == "win32", reason="checked with the real installer instead")
def test_linux_update_waits_then_replaces_and_reopens(site, tmp_path, monkeypatch, qtbot):
    home = tmp_path / "ho me"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    app = home / updates.LINUX_FOLDER
    app.mkdir(parents=True)
    (app / "old").write_text("")
    site("2.0", updates.LINUX_FILE, archive("2.0"))
    update = updates.find_update("1.0", updates.LINUX_FILE)
    path = updates.fetch_update(update, tmp_path / "updates", lambda *_: None)
    running = subprocess.Popen(["sleep", "60"])
    updates.install_update(path, running.pid, app / "ytdownloader")
    qtbot.wait(600)
    assert (app / "old").exists()  # nothing is touched while the app is open
    running.kill()
    running.wait()
    qtbot.waitUntil((home / "opened").exists, timeout=10000)
    assert (home / "opened").read_text() == "2.0\n"
    assert not (app / "old").exists()
    assert not app.with_name("ytdownloader.new").exists()


def test_how_this_copy_can_be_updated(tmp_path, monkeypatch):
    assert updates.updatable_file() is None  # running from source
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "anywhere" / "ytdownloader"))
    assert updates.updatable_file() == ""
    installed = tmp_path / updates.LINUX_FOLDER
    installed.mkdir(parents=True)
    (installed / "unins000.exe").write_text("")
    monkeypatch.setattr(sys, "executable", str(installed / "ytdownloader"))
    expected = updates.WINDOWS_FILE if sys.platform == "win32" else updates.LINUX_FILE
    assert updates.updatable_file() == expected
