"""Application entry point."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from PySide6.QtCore import QLockFile, QStandardPaths
from PySide6.QtGui import QIcon, QImageReader
from PySide6.QtWidgets import QApplication, QMessageBox

import ytdownloader
from ytdownloader import APP_NAME, __version__
from ytdownloader.core.engine import Engine
from ytdownloader.core.settings import Settings
from ytdownloader.ui.main_window import MainWindow
from ytdownloader.ui.theme import apply_theme


def main() -> int:
    app = QApplication(sys.argv)
    assets = Path(ytdownloader.__file__).parent / "assets"
    app.setApplicationName("ytdownloader")
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("ytdownloader")
    app.setWindowIcon(QIcon(str(assets / "icon.ico")))
    apply_theme(app)

    location = QStandardPaths.StandardLocation
    settings_path = Path(QStandardPaths.writableLocation(location.AppConfigLocation))
    settings_path /= "settings.json"
    data = Path(QStandardPaths.writableLocation(location.AppLocalDataLocation))
    settings = Settings.load(settings_path)
    engine = Engine(data / "tools", settings.nightly_engine)
    if "--self-test" in sys.argv:  # checks the packaged executable in CI
        return _self_test(engine)
    # Two windows would resume the same downloads and overwrite each other's queue.
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(settings_path.with_name("app.lock")))
    lock.setStaleLockTime(0)  # only a lock left by a dead process can be taken over
    if not lock.tryLock(0) and lock.error() == QLockFile.LockError.LockFailedError:
        QMessageBox.information(None, APP_NAME, f"{APP_NAME} is already open.")
        return 0
    engine.remove_stale()
    shutil.rmtree(data / "updates", ignore_errors=True)  # left by the previous update
    window = MainWindow(settings, settings_path, engine)
    window.show()
    return app.exec()


def _self_test(engine: Engine) -> int:
    """Install the tools, then check that each one starts from the app."""
    import subprocess

    from ytdownloader.core.engine import child_environment

    if not QApplication.windowIcon().availableSizes():
        raise RuntimeError("the icon could not be read")
    formats = {bytes(name.data()) for name in QImageReader.supportedImageFormats()}
    if not {b"jpg", b"webp"} <= formats:
        raise RuntimeError("thumbnails could not be read")
    engine.install(engine.missing(), lambda *_: None)
    paths = engine.paths()
    suffix = ".exe" if sys.platform == "win32" else ""
    for command in (
        [*paths.base_command(), "--version"],
        [str(paths.ffmpeg_dir / f"ffmpeg{suffix}"), "-version"],
        [str(paths.deno), "--version"],
    ):
        subprocess.run(command, check=True, env=child_environment(), timeout=60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
