; Installateur Windows, par utilisateur : aucun droit administrateur requis.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6E0B9B52-3C1F-4B0E-9C55-5D6E2B3B7A41}
AppName=GRAB-ytb
AppVersion={#AppVersion}
DefaultDirName={autopf}\GRAB-ytb
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=..\src\ytdownloader\assets\icon.ico
UninstallDisplayIcon={app}\ytdownloader.exe
OutputDir=..\dist
OutputBaseFilename=ytdownloader-windows-x64-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\ytdownloader\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{autoprograms}\GRAB-ytb"; Filename: "{app}\ytdownloader.exe"
Name: "{autodesktop}\GRAB-ytb"; Filename: "{app}\ytdownloader.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ytdownloader.exe"; Description: "{cm:LaunchProgram,GRAB-ytb}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\ytdownloader\tools"
