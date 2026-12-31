# Construction : pyinstaller packaging/ytdownloader.spec
from pathlib import Path

root = Path(SPECPATH).parent
package = root / "src" / "ytdownloader"

analysis = Analysis(
    [str(package / "__main__.py")],
    pathex=[str(root / "src")],
    datas=[(str(package / "assets"), "ytdownloader/assets")],
    excludes=["tkinter", "PySide6.QtQml", "PySide6.QtQuick"],
)
executable = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    exclude_binaries=True,
    name="ytdownloader",
    icon=str(package / "assets" / "icon.ico"),
    console=False,
)
COLLECT(executable, analysis.binaries, analysis.datas, name="ytdownloader")
