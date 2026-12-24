; AccessClick installer, built with Inno Setup 6.
;
;     iscc packaging\AccessClick.iss
;
; Assumes `pyinstaller packaging\accessclick.spec` has run. AccessCam.iss
; carries the result, so build this one first. Per-user by default, for the
; reasons given there.

#define AppVersion GetVersionNumbersString(SourcePath + "..\dist\AccessClick\AccessClick.exe")
#define TaskApp "AccessClick"
#define TaskFixHint "To fix it later, run this setup again."

[Setup]
AppId={{D2F0B1C4-93A7-4E58-8C1D-5A0E6F7B3C92}
AppName=AccessClick
AppVersion={#AppVersion}
AppPublisher=John Borek
AppPublisherURL=https://github.com/DrJayBee51/accesscam
AppSupportURL=https://github.com/DrJayBee51/accesscam
VersionInfoVersion={#AppVersion}
; Setup cannot replace the files of a running copy, and cannot close an
; elevated one itself, so it asks. Held by accessclick.__main__.
AppMutex=Local\AccessClick.SingleInstance
DefaultDirName={autopf}\AccessClick
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=commandline dialog
OutputDir=..\dist\installer
OutputBaseFilename=AccessClick-Setup-{#AppVersion}
SetupIconFile=..\assets\accessclick.ico
UninstallDisplayIcon={app}\AccessClick.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
LicenseFile=..\LICENSE
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional shortcuts:"
Name: "elevated"; Description: "&Start at logon, always with administrator rights (asks once, now)"; \
    GroupDescription: "Needed to click on-screen keyboards:"

[InstallDelete]
; An upgrade must not leave the last version's libraries behind.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\AccessClick\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\THIRD-PARTY-NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\packaging\licenses\*"; DestDir: "{app}\licenses"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\AccessClick"; Filename: "{app}\AccessClick.exe"
Name: "{autodesktop}\AccessClick"; Filename: "{app}\AccessClick.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\AccessClick.exe"; Description: "Launch AccessClick now"; Flags: postinstall nowait skipifsilent

#include "logon-task.iss"

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and WizardIsTaskSelected('elevated') then
    RegisterElevationTask();
end;
