; Inno Setup script for SATVEX  -  compiled by build_app.bat into installer\SATVEX_Setup_6.1.2.exe
; Per-user install (no admin rights), Start menu + optional desktop/startup shortcuts, clean uninstall.
; User data lives in %LOCALAPPDATA%\SATVEX\data and is NOT removed on uninstall.

#define AppName "SATVEX"
#define AppVersion "6.1.2"
#define AppExe "SATVEX.exe"

[Setup]
AppId={{8F3C2A51-6B7D-4E2A-9C1F-5A7E0B9D3C42}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=SATVEX
VersionInfoVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=installer
OutputBaseFilename=SATVEX_Setup_6.1.2
SetupIconFile=assets\satvex.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
LZMANumBlockThreads=8
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "startup"; Description: "Start SATVEX when I sign in to Windows"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; remove files from an older version so upgrades are clean (user data is elsewhere)
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\SATVEX\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon
Name: "{userstartup}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: startup

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
function OllamaInstalled(): Boolean;
begin
  Result := FileExists(ExpandConstant('{localappdata}\Programs\Ollama\ollama.exe'))
            or FileExists(ExpandConstant('{commonpf}\Ollama\ollama.exe'));
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and (not WizardSilent()) and (not OllamaInstalled()) then
    MsgBox('SATVEX uses Ollama for AI chat, and Ollama was not found on this PC.' + #13#10 + #13#10 +
           '1. Install Ollama from https://ollama.com' + #13#10 +
           '2. Open a terminal and run:  ollama pull qwen3:4b-instruct' + #13#10 + #13#10 +
           'Tasks, notes, reminders and Image Studio work without it.', mbInformation, MB_OK);
end;
