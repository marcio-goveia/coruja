; Inno Setup 6 script for the Windows installer. Built by packaging/build-windows.sh:
;   iscc /DAppVersion=2.0.0 /DBundleDir=<bundle> /DOutputDir=<dist> /DIconFile=<ico> coruja.iss
; Installs per user by default (no administrator rights needed); the user can choose
; "all users" in the first dialog.

#ifndef AppVersion
  #error AppVersion is required
#endif

[Setup]
AppId={{1C721C2D-C26B-4E98-989F-44537398A6EC}
AppName=Coruja
AppVersion={#AppVersion}
AppVerName=Coruja {#AppVersion}
AppPublisher=marcio-goveia
AppPublisherURL=https://github.com/marcio-goveia/coruja
AppSupportURL=https://github.com/marcio-goveia/coruja/issues
AppUpdatesURL=https://github.com/marcio-goveia/coruja/releases
DefaultDirName={autopf}\Coruja
DefaultGroupName=Coruja
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=commandline dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\..\LICENSE
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\coruja.exe
UninstallDisplayName=Coruja
OutputDir={#OutputDir}
OutputBaseFilename=coruja-{#AppVersion}-windows-x64-setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#BundleDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; Files of an older version that the new one no longer has.
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\Coruja"; Filename: "{app}\coruja.exe"; Comment: "View and control a Tapo C200 camera"
Name: "{autodesktop}\Coruja"; Filename: "{app}\coruja.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\coruja.exe"; Description: "{cm:LaunchProgram,Coruja}"; Flags: nowait postinstall skipifsilent

[Code]
// Version 1.x was called "Tapo C200" (a different AppId): uninstall it quietly first.
// Its settings stay in %LOCALAPPDATA%\tapo-c200 and Coruja imports them on first start.
const
  LegacyUninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{599E1D4C-E602-4AFB-A51D-68C6E0F3D4CB}_is1';

function LegacyUninstaller(var Path: String): Boolean;
begin
  Result := RegQueryStringValue(HKCU, LegacyUninstallKey, 'UninstallString', Path)
    or RegQueryStringValue(HKLM, LegacyUninstallKey, 'UninstallString', Path);
  if Result then
    Path := RemoveQuotes(Path);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Path: String;
  ResultCode: Integer;
begin
  if (CurStep = ssInstall) and LegacyUninstaller(Path) then
    Exec(Path, '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;
