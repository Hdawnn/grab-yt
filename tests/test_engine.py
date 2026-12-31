import hashlib
import io
import zipfile

import pytest

from ytdownloader.core import engine as engine_module
from ytdownloader.core.engine import Engine, EngineError, Tool, parse_checksum, tools_for

A, B = "a" * 64, "b" * 64


def make_zip(content: bytes, name="outil") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        bundle.writestr(f"dossier/{name}", content)
        bundle.writestr("dossier/inutile", b"x")
    return buffer.getvalue()


class Response(io.BytesIO):
    headers = {}  # noqa: RUF012


@pytest.fixture
def site(monkeypatch):
    files = {}

    def publish(content, digest=None, name="outil"):
        archive = make_zip(content, name)
        files["https://t/a.zip"] = archive
        digest = digest or hashlib.sha256(archive).hexdigest()
        files["https://t/sums"] = f"{digest}  a.zip\n".encode()

    monkeypatch.setattr(engine_module, "open_url", lambda url: Response(files[url]))
    return publish


@pytest.fixture
def engine(tmp_path):
    tool = Tool("outil", "https://t", "a.zip", "sums", ("outil",), only_executables=True)
    return Engine(tmp_path / "tools", tools={"outil": tool})


def install(engine):
    return engine.install(["outil"], lambda *_: None)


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


def test_unsupported_platform():
    with pytest.raises(EngineError):
        tools_for("Darwin", "arm64")


def test_install_then_update_then_cleanup(site, engine):
    site(b"v1")
    assert engine.missing() == ["outil"]
    assert install(engine) == ["outil"]
    assert install(engine) == []
    assert engine.missing() == []
    old = engine._executable("outil")
    assert old.read_bytes() == b"v1"
    assert not (old.parent / "inutile").exists()

    site(b"v2")
    assert install(engine) == ["outil"]
    assert old.exists()  # un téléchargement en cours peut encore l'utiliser
    engine.remove_stale()
    assert not old.exists()
    assert engine._executable("outil").read_bytes() == b"v2"


def test_corrupted_download_keeps_current_version(site, engine):
    site(b"v1")
    install(engine)
    site(b"v2", digest=A)
    with pytest.raises(EngineError, match="empreinte"):
        install(engine)
    assert engine._executable("outil").read_bytes() == b"v1"
    assert not list(engine.root.glob("tmp-*"))


def test_archive_without_executable(site, engine):
    site(b"v1", name="autre")
    with pytest.raises(EngineError, match="absent"):
        install(engine)
