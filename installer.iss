#define AppName "Dota 2 Mod Updater"
#define FixerName "Fix Matchmaking"
#ifndef AppVersion
  #define AppVersion "1.2.1"
#endif
#define AppExeName "Dota 2 Mod Updater.exe"

[Setup]
AppId={{D3481CB5-43FC-4B85-9ED6-7ED19C07B4BA}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=arvindesuuuuuuuuuu
DefaultDirName=D:\Dota 2 Startup\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=assets\dota2-mod-updater.ico
UninstallDisplayIcon={app}\{#AppExeName}
OutputDir=Release
OutputBaseFilename=Dota 2 Mod Updater Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "Release\{#AppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "assets\dota2-fix-matchmaking.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\{#AppExeName}"
Name: "{autodesktop}\{#FixerName}"; Filename: "{app}\{#AppExeName}"; Parameters: "--fix-matchmaking"; WorkingDir: "{app}"; IconFilename: "{app}\dota2-fix-matchmaking.ico"
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\{#AppExeName}"
Name: "{autoprograms}\{#FixerName}"; Filename: "{app}\{#AppExeName}"; Parameters: "--fix-matchmaking"; WorkingDir: "{app}"; IconFilename: "{app}\dota2-fix-matchmaking.ico"
