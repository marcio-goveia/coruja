; Inno Setup 6 script for the Windows installer. Built by packaging/build-windows.sh:
;   iscc /DAppVersion=1.1.0 /DBundleDir=<bundle> /DOutputDir=<dist> /DIconFile=<ico> tapo-c200.iss
; Installs per user by default (no administrator rights needed); the user can choose
; "all users" in the first dialog.

#ifndef AppVersion
  #error AppVersion is required
#endif

[Setup]
AppId={{599E1D4C-E602-4AFB-A51D-68C6E0F3D4CB}
AppName=Tapo C200
AppVersion={#AppVersion}
AppVerName=Tapo C200 {#AppVersion}
AppPublisher=marcio-goveia
AppPublisherURL=https://github.com/marcio-goveia/tapo-c200
AppSupportURL=https://github.com/marcio-goveia/tapo-c200/issues
AppUpdatesURL=https://github.com/marcio-goveia/tapo-c200/releases
DefaultDirName={autopf}\Tapo C200
DefaultGroupName=Tapo C200
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=commandline dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\..\LICENSE
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\tapo-c200.exe
UninstallDisplayName=Tapo C200
OutputDir={#OutputDir}
OutputBaseFilename=tapo-c200-{#AppVersion}-windows-x64-setup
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
Name: "{autoprograms}\Tapo C200"; Filename: "{app}\tapo-c200.exe"; Comment: "View and control a Tapo C200 camera"
Name: "{autodesktop}\Tapo C200"; Filename: "{app}\tapo-c200.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\tapo-c200.exe"; Description: "{cm:LaunchProgram,Tapo C200}"; Flags: nowait postinstall skipifsilent
