"""Point d'entrée de l'application."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QLocale, QStandardPaths, QTranslator
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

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
    app.setWindowIcon(QIcon(str(assets / "icon.png")))
    translator = QTranslator(app)
    folder = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if translator.load(QLocale(QLocale.Language.French), "qtbase", "_", folder):
        app.installTranslator(translator)
    apply_theme(app)

    location = QStandardPaths.StandardLocation
    settings_path = Path(QStandardPaths.writableLocation(location.AppConfigLocation))
    settings_path /= "settings.json"
    data = Path(QStandardPaths.writableLocation(location.AppLocalDataLocation))
    settings = Settings.load(settings_path)
    engine = Engine(data / "tools", settings.nightly_engine)
    if "--self-test" in sys.argv:  # contrôle de l'exécutable empaqueté en CI
        return _self_test(engine)
    engine.remove_stale()
    window = MainWindow(settings, settings_path, engine)
    window.show()
    return app.exec()


def _self_test(engine: Engine) -> int:
    """Installe les outils puis vérifie que chacun démarre depuis l'application."""
    import subprocess

    from ytdownloader.core.engine import child_environment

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
