; ============================================================================
; TrayBeam Cyber Café & Print Shop Edition — Official Windows Setup Installer
; Installs binary cleanly to %LOCALAPPDATA%\Programs\TrayBeam Cyber Cafe
; User data, DB, PINs, certs & web UI updates live in %LOCALAPPDATA%\TrayBeamCafe
; (Zero clutter in Downloads/Desktop, full Add/Remove Programs + Uninstall!)
; ============================================================================

#define MyAppName "TrayBeam Cyber Cafe"
#define MyAppDisplayName "TrayBeam Cyber Café"
#define MyAppVersion "3.1.0"
#define MyAppPublisher "TrayBeam"
#define MyAppURL "https://traybeam.in"
#define MyAppSupportURL "https://traybeam.in"
#define MyAppSupportPhone "+91 8581868466"
#define MyAppExeName "TrayBeamCafe.exe"

[Setup]
AppId={{7D9B4C2A-8F31-4E5B-A96E-2C41F8B7D310}
AppName={#MyAppDisplayName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppDisplayName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppSupportURL}
AppSupportPhone={#MyAppSupportPhone}
AppUpdatesURL={#MyAppURL}
AppComments=Silent background printing, customer QR dropzone, and counter studio for Cyber Cafes & CSCs.
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppDisplayName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\..\releases
OutputBaseFilename=TrayBeamCafe-Setup
SetupIconFile=..\assets\traybeam.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppDisplayName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
RestartApplications=no
ArchitecturesInstallIn64BitMode=x64compatible
VersionInfoVersion=3.1.0.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppDisplayName} Installer
VersionInfoProductName={#MyAppDisplayName}
VersionInfoProductVersion={#MyAppVersion}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &Desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "autostart"; Description: "Start {#MyAppDisplayName} automatically when I sign in to Windows"; GroupDescription: "Startup options:"; Flags: unchecked

[Files]
Source: "..\..\releases\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\assets\traybeam.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\setup_firewall.bat"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppDisplayName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\traybeam.ico"; Comment: "Open TrayBeam Cyber Café Counter Control Studio"
Name: "{autodesktop}\{#MyAppDisplayName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\traybeam.ico"; Tasks: desktopicon; Comment: "Open TrayBeam Cyber Café Counter Control Studio"
Name: "{autoprograms}\TrayBeam Setup Firewall"; Filename: "{app}\setup_firewall.bat"; IconFilename: "{app}\traybeam.ico"; Comment: "Allow customer Wi-Fi & 5G kiosk ports through Windows Firewall"
Name: "{autoprograms}\TrayBeam Data Folder"; Filename: "{localappdata}\TrayBeamCafe"; Comment: "Open TrayBeam user data, database & dropzone storage folder"
Name: "{autoprograms}\Uninstall {#MyAppDisplayName}"; Filename: "{uninstallexe}"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "TrayBeamCyberCafe"; ValueData: """{app}\{#MyAppExeName}"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppDisplayName} now"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Clean app program files cleanly while preserving user DB/settings in %LOCALAPPDATA%\TrayBeamCafe
; so upgrading or reinstalling never wipes shop orders, rates, or Staff IDs!
Type: files; Name: "{app}\traybeam.ico"
