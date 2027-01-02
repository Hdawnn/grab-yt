import hashlib
import http.client
import io
import zipfile

import pytest

from ytdownloader.core import engine as engine_module
from ytdownloader.core.engine import Engine, EngineError, Tool, parse_checksum, tools_for

A, B = "a" * 64, "b" * 64


def make_zip(content: bytes, name="tool") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        bundle.writestr(f"folder/{name}", content)
        bundle.writestr("folder/shared.dll", b"x")
        bundle.writestr("folder/unused", b"x")
    return buffer.getvalue()


class Response(io.BytesIO):
    headers = {}  # noqa: RUF012


@pytest.fixture
def site(monkeypatch):
    files = {}

    def publish(content, digest=None, name="tool"):
        archive = make_zip(content, name)
        files["https://t/a.zip"] = archive
        digest = digest or hashlib.sha256(archive).hexdigest()
        files["https://t/sums"] = f"{digest}  a.zip\n".encode()

    monkeypatch.setattr(engine_module, "open_url", lambda url: Response(files[url]))
    return publish


@pytest.fixture
def engine(tmp_path):
    tool = Tool("tool", "https://t", "a.zip", "sums", ("tool",), kept=("tool", "*.dll"))
    return Engine(tmp_path / "tools", tools={"tool": tool})


def install(engine):
    return engine.install(["tool"], lambda *_: None)


def test_parse_checksum():
    assert parse_checksum(f"{A}  x\n{B.upper()} *y", "y") == B
    assert parse_checksum(f"Algorithm : SHA256\nHash : {A.upper()}\nPath : C:\\x", "z") == A
    with pytest.raises(EngineError):
        parse_checksum(f"{A}  x\n{B}  y", "z")


@pytest.mark.parametrize(
    "target", [("Windows", "AMD64"), ("Linux", "x86_64"), ("Linux", "aarch64")]
)
def test_supported_platforms(target):
    tools = tools_for(*target, nightly=True)
    assert "nightly" in tools["yt-dlp"].base_url
    assert all(tool.base_url.startswith("https://github.com/") for tool in tools.values())


def test_ffmpeg_for_windows_comes_with_its_libraries():
    ffmpeg = tools_for("Windows", "AMD64")["ffmpeg"]
    assert "shared" in ffmpeg.archive
    assert "*.dll" in ffmpeg.kept


def test_unsupported_platform():
    with pytest.raises(EngineError):
        tools_for("Darwin", "arm64")


def test_install_then_update_then_cleanup(site, engine):
    site(b"v1")
    assert engine.missing() == ["tool"]
    assert install(engine) == ["tool"]
    assert install(engine) == []
    assert engine.missing() == []
    old = engine._executable("tool")
    assert old.read_bytes() == b"v1"
    assert (old.parent / "shared.dll").exists()
    assert not (old.parent / "unused").exists()

    site(b"v2")
    assert install(engine) == ["tool"]
    assert old.exists()  # a download in progress may still use it
    engine.remove_stale()
    assert not old.exists()
    assert engine._executable("tool").read_bytes() == b"v2"


def test_corrupted_download_keeps_current_version(site, engine):
    site(b"v1")
    install(engine)
    site(b"v2", digest=A)
    with pytest.raises(EngineError, match="checksum"):
        install(engine)
    assert engine._executable("tool").read_bytes() == b"v1"
    assert not list(engine.root.glob("tmp-*"))


def test_archive_without_executable(site, engine):
    site(b"v1", name="other")
    with pytest.raises(EngineError, match="missing"):
        install(engine)


def test_garbled_answer_is_an_ordinary_failure(monkeypatch, engine, tmp_path):
    def garbled(url):
        raise http.client.BadStatusLine("?")

    monkeypatch.setattr(engine_module, "open_url", garbled)
    with pytest.raises(EngineError):
        install(engine)
    with pytest.raises(EngineError):
        engine_module.download("https://t/a", tmp_path / "a", A, "it", lambda *_: None)
