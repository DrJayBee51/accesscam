; The startup task that runs a program as administrator, shared by both
; installers. Before including this, define:
;
;     TaskApp      the task's name, which is also the exe's name
;     TaskFixHint  what to do later if registering it fails (no apostrophes)

[Code]
const
  TaskName = '{#TaskApp}';

function TaskExists(): Boolean;
var
  ResultCode: Integer;
begin
  Exec('schtasks.exe', '/query /tn ' + TaskName, '', SW_HIDE,
    ewWaitUntilTerminated, ResultCode);
  Result := (ResultCode = 0);
  Log('{#TaskApp}: logon task "' + TaskName + '" present: ' + IntToStr(Ord(Result)));
end;

procedure ReportTaskRemovalFailed(const Detail: String);
var
  Msg: String;
begin
  Msg := '{#TaskApp} was uninstalled, but its "start at logon" task could ' +
    'not be removed' + Detail + '. It will fail harmlessly at every future ' +
    'logon, pointing at software that is no longer there.' +
    Chr(13) + Chr(10) + Chr(13) + Chr(10) +
    'Remove it yourself from an Administrator prompt with:' +
    Chr(13) + Chr(10) + '  schtasks /delete /tn ' + TaskName + ' /f';
  Log('{#TaskApp}: ' + Msg);
  // A silent/unattended uninstall (an IT deployment script, say) must never
  // block on a dialog nobody is watching to click - it would hang forever,
  // which is a far worse failure than a task that outlives the app.
  if not UninstallSilent() then
    MsgBox(Msg, mbInformation, MB_OK);
end;

procedure RemoveLogonTask();
var
  ResultCode: Integer;
begin
  if not TaskExists() then
    exit;

  // Plain attempt first, no elevation prompt. The task was registered with
  // /rl highest, which needs an elevated process to *create* - but deletion
  // does not carry the same restriction for a task's own creator, and asking
  // for administrator rights when they may not be needed is exactly the
  // instinct M4.4 argued against.
  Log('{#TaskApp}: removing the logon task without elevation');
  Exec('schtasks.exe', '/delete /tn ' + TaskName + ' /f', '', SW_HIDE,
    ewWaitUntilTerminated, ResultCode);

  if not TaskExists() then
  begin
    Log('{#TaskApp}: logon task removed');
    exit;
  end;

  // Only now ask - ShellExec's 'runas' verb prompts UAC for this one command,
  // not for the whole uninstaller, the same on-demand pattern AccessCam's own
  // "Restart as administrator" button uses (main_window.py, relaunch_elevated).
  Log('{#TaskApp}: unelevated removal did not take - asking for elevation');
  if not ShellExec('runas', 'schtasks.exe', '/delete /tn ' + TaskName + ' /f',
    '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
  begin
    Log('{#TaskApp}: the elevation prompt was declined or failed to launch');
    ReportTaskRemovalFailed(' automatically');
    exit;
  end;

  if TaskExists() then
  begin
    Log('{#TaskApp}: task still present after an elevated removal attempt');
    ReportTaskRemovalFailed('');
  end
  else
    Log('{#TaskApp}: logon task removed after elevating');
end;

procedure ReportTaskRegistrationFailed();
begin
  if WizardSilent() then
    exit;
  MsgBox('{#TaskApp} is installed, but the task that starts it with ' +
    'administrator rights could not be registered.' +
    Chr(13) + Chr(10) + Chr(13) + Chr(10) +
    '{#TaskApp} will still run. Without administrator rights, on-screen ' +
    'keyboards and windows running as administrator ignore the pointer ' +
    'and its clicks.' +
    Chr(13) + Chr(10) + Chr(13) + Chr(10) +
    '{#TaskFixHint}',
    mbInformation, MB_OK);
end;

procedure RegisterElevationTask();
var
  ResultCode: Integer;
  Exe: String;
begin
  Exe := ExpandConstant('{app}\{#TaskApp}.exe');

  // The app registers its own task rather than this script composing a
  // schtasks command line: one definition of what the task runs, in the place
  // that also reads it back and decides whether it is current.
  //
  // Plain attempt first - a machine-wide install is already elevated, and
  // asking twice for rights we hold would be its own small insult.
  Log('{#TaskApp}: registering the elevated startup task');
  if Exec(Exe, '--register-task', '', SW_HIDE, ewWaitUntilTerminated, ResultCode) and
     (ResultCode = 0) then
  begin
    Log('{#TaskApp}: startup task registered without elevating');
    exit;
  end;

  // Creating a task at /rl highest needs administrator rights. This is the
  // single prompt the design spends deliberately, here rather than at every
  // launch: see docs/RUNNING.md on why a UAC prompt is the one dialog the
  // person this is built for cannot answer.
  Log('{#TaskApp}: asking for elevation to register the startup task');
  if not ShellExec('runas', Exe, '--register-task', '', SW_HIDE,
    ewWaitUntilTerminated, ResultCode) then
  begin
    Log('{#TaskApp}: the elevation prompt was declined or failed to launch');
    ReportTaskRegistrationFailed();
    exit;
  end;

  if ResultCode <> 0 then
  begin
    Log('{#TaskApp}: --register-task returned ' + IntToStr(ResultCode));
    ReportTaskRegistrationFailed();
  end
  else
    Log('{#TaskApp}: startup task registered');
end;

function ExeIsFree(): Boolean;
var
  Exe: String;
  Stream: TFileStream;
begin
  Exe := ExpandConstant('{app}\{#TaskApp}.exe');
  Result := True;
  if not FileExists(Exe) then
    exit;
  try
    Stream := TFileStream.Create(Exe, fmOpenReadWrite or fmShareExclusive);
    Stream.Free;
  except
    Result := False;
  end;
end;

// Before any file is touched. A running copy holds its own exe, and one that
// has just been quit can hold it a little longer, so wait before giving up.
// Finding out halfway through offers "Skip this file", which breaks the install.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Tries: Integer;
begin
  Result := '';
  Tries := 0;
  while not ExeIsFree() do
  begin
    Tries := Tries + 1;
    if Tries > 30 then
    begin
      Log('{#TaskApp}: the exe is still in use - stopping before any change');
      Result := '{#TaskApp} is still running, so it cannot be replaced. ' +
        'Nothing has been changed.' + Chr(13) + Chr(10) + Chr(13) + Chr(10) +
        'Quit {#TaskApp}, then run this setup again. If you already have, end ' +
        '{#TaskApp} in Task Manager first.';
      exit;
    end;
    Sleep(500);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  // Before the files go, in case reading the task's command ever needs them -
  // it does not today, but a check that only works by luck is worth avoiding.
  if CurUninstallStep = usUninstall then
    RemoveLogonTask();
end;
