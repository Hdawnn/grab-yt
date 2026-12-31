; Per-user Windows installer: no administrator rights needed.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6E0B9B52-3C1F-4B0E-9C55-5D6E2B3B7A41}
AppName=grab-yt
AppVersion={#AppVersion}
DefaultDirName={autopf}\grab-yt
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=..\src\ytdownloader\assets\icon.ico
UninstallDisplayIcon={app}\ytdownloader.exe
OutputDir=..\dist
OutputBaseFilename=grab-yt-windows-x64-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; Makes Windows reload the icon of an app it already knows.
ChangesAssociations=yes

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
; Shortcuts under the name used until 1.2.0
Type: files; Name: "{autoprograms}\GRAB-ytb.lnk"
Type: files; Name: "{autodesktop}\GRAB-ytb.lnk"

[Files]
Source: "..\dist\ytdownloader\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{autoprograms}\grab-yt"; Filename: "{app}\ytdownloader.exe"
Name: "{autodesktop}\grab-yt"; Filename: "{app}\ytdownloader.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ytdownloader.exe"; Description: "{cm:LaunchProgram,grab-yt}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\ytdownloader\tools"
