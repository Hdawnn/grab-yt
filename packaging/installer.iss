; Per-user Windows installer: no administrator rights needed.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
; The release checks also build an installer under the former name, to test the upgrade.
#ifndef AppName
  #define AppName "Grab"
#endif

[Setup]
AppId={{6E0B9B52-3C1F-4B0E-9C55-5D6E2B3B7A41}
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={autopf}\{#AppName}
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
; Shortcuts under the former names
Type: files; Name: "{autoprograms}\grab-yt.lnk"
Type: files; Name: "{autodesktop}\grab-yt.lnk"
Type: files; Name: "{autoprograms}\GRAB-ytb.lnk"
Type: files; Name: "{autodesktop}\GRAB-ytb.lnk"

[Files]
Source: "..\dist\ytdownloader\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\ytdownloader.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\ytdownloader.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ytdownloader.exe"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\ytdownloader.exe"; Flags: nowait; Check: StartedByTheApp

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\ytdownloader\tools"
Type: filesandordirs; Name: "{localappdata}\ytdownloader\updates"

[Code]
// To update itself, the app starts this installer with /WAITPID=<its process> and then closes.
function OpenProcess(Access: DWORD; Inherit: BOOL; Id: DWORD): THandle;
  external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(Handle: THandle; Milliseconds: DWORD): DWORD;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): BOOL;
  external 'CloseHandle@kernel32.dll stdcall';

function AppProcess: Integer;
begin
  Result := StrToIntDef(ExpandConstant('{param:waitpid|0}'), 0);
end;

function StartedByTheApp: Boolean;
begin
  Result := AppProcess <> 0;
end;

function InitializeSetup: Boolean;
var
  Process: THandle;
begin
  Result := True;
  if not StartedByTheApp then
    Exit;
  Process := OpenProcess($100000, False, AppProcess);  // allowed to wait for it
  if Process <> 0 then
  begin
    WaitForSingleObject(Process, 60000);
    CloseHandle(Process);
  end;
end;
