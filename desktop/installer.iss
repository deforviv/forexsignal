#define MyAppName "Forex Signal Intelligence"
#define MyAppVersion "1.1.0"
#define MyAppPublisher "Forex Signal Intelligence"
#define MyAppExeName "ForexSignalIntelligence.exe"

[Setup]
AppId={{7EA30272-5C93-4EA8-AEDC-9589BC34FC54}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\Forex Signal Intelligence
DisableProgramGroupPage=yes
OutputDir=dist\installer
OutputBaseFilename=ForexSignalIntelligence-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
UninstallDisplayIcon={app}\{#MyAppExeName}
CloseApplications=yes

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Files]
Source: "dist\ForexSignalIntelligence\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Forex Signal Intelligence"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\Forex Signal Intelligence"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Créer une icône sur le Bureau"; GroupDescription: "Raccourcis :"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Lancer Forex Signal Intelligence"; Flags: nowait postinstall skipifsilent
