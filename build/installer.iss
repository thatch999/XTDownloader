; Inno Setup Script for XT Downloader (Lightweight Windows Core Installer)
; Compile with Inno Setup 6 (ISCC.exe build\installer.iss) after running build\build_core.py

#define MyAppName "XT Downloader"
#define MyAppVersion "4.4.0"
#define MyAppPublisher "XT Downloader"
#define MyAppURL "https://github.com/thatch999/XTDownloader"
#define MyAppExeName "XTDownloader.exe"

[Setup]
AppId={{8D6B2A1E-9C4F-4E31-B72A-XT0004300001}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
DefaultDirName={autopf}\XT Downloader
DefaultGroupName={#MyAppName}
PrivilegesRequired=lowest
OutputDir=..\release_output
OutputBaseFilename=XT_Downloader_Setup_{#MyAppVersion}
SetupIconFile=..\frontend\logo.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "สร้างไอคอนบนหน้าจอ Desktop"; GroupDescription: "ทางลัดเพิ่มเติม:"
Name: "autostart"; Description: "เปิด XT Downloader อัตโนมัติพร้อม Windows (ย่อลง System Tray)"; GroupDescription: "การเริ่มต้น:"

[Files]
Source: "..\dist\XTDownloader\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "XTDownloader"; ValueData: """{app}\{#MyAppExeName}"" --minimized"; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "เปิดใช้งาน XT Downloader ทันที"; Flags: nowait postinstall skipifsilent
