; Inno Setup Script for Naukri Job Search & Application Assistant
; Compile with Inno Setup Compiler (ISCC.exe): iscc installer.iss

#define MyAppName "Naukri Job Assistant"
; The version comes from the VERSION file, which the app reads too.
#define VersionFile FileOpen(SourcePath + "VERSION")
#define MyAppVersion Trim(FileRead(VersionFile))
#expr FileClose(VersionFile)
#define MyAppPublisher "Job Assistant Tools"
#define MyAppExeName "NaukriJobAssistant.exe"

[Setup]
AppId={{8D4F6E2A-9B3C-4F1E-A5C2-1D7E8F9A0B1C}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
PrivilegesRequired=lowest
OutputDir=dist_installer
OutputBaseFilename=NaukriJobAssistant_Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=assets\app_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
CloseApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Clear program files of the previous version. Settings and job history are stored elsewhere.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\NaukriJobAssistant\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[UninstallRun]
; Remove the daily run, if the user switched it on (core/schedule.py uses the same name).
Filename: "{sys}\schtasks.exe"; Parameters: "/delete /tn ""Naukri Job Assistant daily run"" /f"; Flags: runhidden; RunOnceId: "DailyRun"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#MyAppExeName}"; Flags: nowait; Check: ShouldRelaunch

[Code]
function ShouldRelaunch: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:relaunch|0}') = '1');
end;
