[Setup]
AppId={{783B3A61-0B78-42DF-BD09-A1E2A132401C}
AppName=PaperDock
AppVersion={#AppVersion}
AppPublisher=PaperDock
AppPublisherURL=https://github.com/chou8157/paperdock
VersionInfoVersion={#AppVersion}.0
DefaultDirName={localappdata}\Programs\PaperDock
UninstallDisplayIcon={app}\PaperDock.exe
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
DisableProgramGroupPage=yes
WizardStyle=modern
SetupIconFile=..\build\desktop\PaperDock.ico
OutputDir=..\dist
OutputBaseFilename=PaperDock-{#AppVersion}-Windows-x64-Setup
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[Files]
Source: "..\build\desktop\frozen\PaperDock\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\PaperDock"; Filename: "{app}\PaperDock.exe"
Name: "{autodesktop}\PaperDock"; Filename: "{app}\PaperDock.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\PaperDock.exe"; Description: "{cm:LaunchProgram,PaperDock}"; Flags: nowait postinstall skipifsilent
