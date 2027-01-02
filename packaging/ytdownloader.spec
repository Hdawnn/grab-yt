# Build with: pyinstaller packaging/ytdownloader.spec
import re
import sys
from pathlib import Path

root = Path(SPECPATH).parent
package = root / "src" / "ytdownloader"
version = re.search(r'__version__ = "([\d.]+)"', (package / "__init__.py").read_text())[1]
identity = None
if sys.platform == "win32":  # Windows shows this name in notifications and in the task manager
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo,
        StringFileInfo,
        StringStruct,
        StringTable,
        VarFileInfo,
        VarStruct,
        VSVersionInfo,
    )

    numbers = (*map(int, version.split(".")), 0)
    names = dict.fromkeys(("FileDescription", "ProductName"), "Grab")
    # Without FileVersion, .NET programs ignore every other field.
    names |= dict.fromkeys(("FileVersion", "ProductVersion"), version)
    strings = [StringStruct(key, value) for key, value in names.items()]
    identity = VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[
            StringFileInfo([StringTable("040904B0", strings)]),
            VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
        ],
    )

analysis = Analysis(
    [str(package / "__main__.py")],
    pathex=[str(root / "src")],
    datas=[(str(package / "assets"), "ytdownloader/assets")],
    excludes=["tkinter", "PySide6.QtQml", "PySide6.QtQuick"],
)
# Parts of Qt that this app never uses: 3D without a graphics card, translations...
unused = re.compile(r"opengl32sw|qdirect2d|[/\\]translations[/\\]")
for files in (analysis.binaries, analysis.datas):
    files[:] = [entry for entry in files if not unused.search(entry[0])]
executable = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    exclude_binaries=True,
    name="ytdownloader",
    icon=str(package / "assets" / "icon.ico"),
    console=False,
    version=identity,
)
COLLECT(executable, analysis.binaries, analysis.datas, name="ytdownloader")
