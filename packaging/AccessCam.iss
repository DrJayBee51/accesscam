; AccessCam installer, built with Inno Setup 6 (https://jrsoftware.org/isinfo.php).
;
;     iscc packaging\AccessCam.iss
;
; Assumes the PyInstaller build already exists at dist\AccessCam\ - build it
; first with `pyinstaller packaging\accesscam.spec`.
;
; Deliberately a per-user install with no elevation required to run or to
; install. AccessCam wants administrator rights for hover-driven UI (see
; docs/RUNNING.md on UIPI), but requiring them here would lock out anyone who
; is not an administrator of their own machine - a real case in the schools
; and rehab centres this is aimed at. The app says so in its own window (the
; elevation banner) and offers a way up from there; the installer's job is
; only to get it onto the machine.

#define AppVersion GetVersionNumbersString(SourcePath + "..\dist\AccessCam\AccessCam.exe")

#define TaskApp "AccessCam"
#define TaskFixHint "To fix it later: right-click AccessCam, Run as administrator, then tick ""Start when I log in"" on the Application tab."
; Built separately and carried whole, so AccessClick is one program with one
; uninstaller however it arrived. Compile AccessClick.iss before this.
#define ClickVersion GetVersionNumbersString(SourcePath + "..\dist\AccessClick\AccessClick.exe")
#define ClickSetup "AccessClick-Setup-" + ClickVersion + ".exe"

[Setup]
AppId={{6B6E2A0E-6E1B-4C6B-9A4A-2E7B7B5A2F41}
AppName=AccessCam
AppVersion={#AppVersion}
AppPublisher=John Borek
AppPublisherURL=https://github.com/DrJayBee51/accesscam
AppSupportURL=https://github.com/DrJayBee51/accesscam
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\AccessCam
DefaultGroupName=AccessCam
; lowest, not admin: see the note above. autopf resolves to a per-user
; directory when not elevated and Program Files when it is, so the same
; script serves both without a second code path.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=commandline dialog
OutputDir=..\dist\installer
OutputBaseFilename=AccessCam-Setup-{#AppVersion}
SetupIconFile=..\assets\accesscam.ico
UninstallDisplayIcon={app}\AccessCam.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
DisableWelcomePage=no
LicenseFile=..\LICENSE
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional shortcuts:"
; Ticked by default, and the only thing in this installer that asks for
; administrator rights. AccessCam is close to useless unelevated - UIPI drops
; its input for on-screen keyboards and for any window running as
; administrator - and the one route to elevation that never raises a UAC
; prompt is a scheduled task, which needs administrator rights to *create*.
; Doing it here spends that prompt while a mouse is still in someone's hand.
; Declining leaves AccessCam installed and working, with the Application tab
; offering the same thing later.
Name: "elevated"; Description: "&Always run AccessCam with administrator rights (asks once, now)"; \
    GroupDescription: "Elevation:"
Name: "accessclick"; Description: "Also &install AccessClick, which clicks when you hold the cursor still"; \
    GroupDescription: "Clicking:"; Flags: unchecked

[Files]
Source: "..\dist\AccessCam\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Still installed although nothing shortcuts to it any more: it is the escape
; hatch for a machine where AccessCam's own handover does not work, and
; RUNNING.md tells people to point a shortcut at it.
Source: "..\tools\launch-elevated.vbs"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\installer\{#ClickSetup}"; DestDir: "{tmp}"; Flags: deleteafterinstall nocompression; Tasks: accessclick

; PyInstaller 6 relocates everything non-binary under _internal\ to keep the
; app folder tidy, which is fine for artwork and DLLs nobody goes looking for
; but defeats the point of a licence notice: it has to be somewhere a curious
; user - or their IT department - finds it without digging. Placed at the
; installed root, sourced straight from the repository rather than through
; PyInstaller, since installed layout is this script's job, not the build's.
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\THIRD-PARTY-NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\packaging\licenses\*"; DestDir: "{app}\licenses"; Flags: ignoreversion

[Icons]
; One entry, not two. AccessCam hands over to its own elevated copy through
; the startup task whenever it finds itself unelevated, so every way of
; starting it - this shortcut, the desktop icon, a taskbar pin, the exe itself
; - ends up elevated. A second "start elevated" entry beside this one would
; only imply that this one is not.
Name: "{group}\AccessCam"; Filename: "{app}\AccessCam.exe"
Name: "{group}\Uninstall AccessCam"; Filename: "{uninstallexe}"
Name: "{autodesktop}\AccessCam"; Filename: "{app}\AccessCam.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\AccessCam.exe"; Description: "Launch AccessCam now"; Flags: postinstall nowait skipifsilent unchecked

[UninstallDelete]
; PyInstaller's own output only. Config (config.json) and the log live in
; %APPDATA%\AccessCam and are deliberately left alone below - settings tuned
; over days of real use are not the installer's to discard.
Type: filesandordirs; Name: "{app}"

#include "logon-task.iss"

[Code]
procedure InstallAccessClick();
var
  ResultCode: Integer;
  Params, Tasks: String;
begin
  // The same choices as this install: who for, and which shortcuts and rights.
  if IsAdminInstallMode() then
    Params := '/ALLUSERS'
  else
    Params := '/CURRENTUSER';
  if WizardIsTaskSelected('elevated') then
    Tasks := 'elevated';
  if WizardIsTaskSelected('desktopicon') then
  begin
    if Tasks <> '' then
      Tasks := Tasks + ',';
    Tasks := Tasks + 'desktopicon';
  end;
  Params := Params + ' /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /TASKS="' + Tasks + '"';

  Log('AccessCam: installing AccessClick with ' + Params);
  if Exec(ExpandConstant('{tmp}\{#ClickSetup}'), Params, '', SW_HIDE,
    ewWaitUntilTerminated, ResultCode) and (ResultCode = 0) then
    exit;

  Log('AccessCam: AccessClick setup returned ' + IntToStr(ResultCode));
  if not WizardSilent() then
    MsgBox('AccessCam is installed, but AccessClick could not be.' +
      Chr(13) + Chr(10) + Chr(13) + Chr(10) +
      'If AccessClick is running, exit it and run this setup again.',
      mbInformation, MB_OK);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep <> ssPostInstall then
    exit;
  // After the files are in place - it runs the installed exe - and before the
  // [Run] entry offers to launch AccessCam, so that "Launch AccessCam now"
  // already comes up elevated.
  if WizardIsTaskSelected('elevated') then
    RegisterElevationTask();
  if WizardIsTaskSelected('accessclick') then
    InstallAccessClick();
end;
