; Inno Setup script for db_comparator (GUI + CLI bundled in one installer).
; Built in CI with PyInstaller output in dist/:
;   iscc packaging\windows\installer.iss
; The AppSource define can override the GUI directory during local builds:
;   iscc /DAppSource="..\..\dist_gui\dbcomparator" packaging\windows\installer.iss

#define MyAppName "db_comparator"
; CI passes the real version from pyproject.toml (/DMyAppVersion=...);
; the define below is only the fallback for local builds.
#ifndef MyAppVersion
#define MyAppVersion "0.10.0"
#endif
#define MyAppExeName "dbcomparator.exe"
#define MyAppCliName "dbcomparator-cli.exe"

#ifndef AppSource
#define AppSource "..\..\dist\dbcomparator"
#endif

#ifndef CliSource
#define CliSource "..\..\dist\dbcomparator-cli"
#endif

[Setup]
AppId={{5A085522-99CE-4345-9146-238190C82397}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher="Pavel Kiselev"
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
SetupIconFile=..\icons\dbcomparator.ico
OutputDir=output
OutputBaseFilename=dbcomparator-setup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
ArchitecturesAllowed=x64compatible
; Per-machine install by default: {autopf} resolves to %ProgramFiles% and the
; uninstall entry is registered under HKLM, so dbComparator shows up in
; "Apps & features" (Установленные приложения) for every user of the machine.
; Inno 6.3+ also offers a choice dialog / /ALLUSERS / /CURRENTUSER flags.
PrivilegesRequiredOverridesAllowed=dialog commandline
UninstallDisplayIcon={app}\{#MyAppExeName}
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; \
    Description: "{cm:CreateDesktopIcon}"; \
    GroupDescription: "{cm:AdditionalIcons}"; \
    Flags: unchecked

; GUI and CLI bundles are installed into ONE directory ({app}): their
; _internal trees are merged. This is safe only while both bundles come
; from the same Python/PyInstaller environment - the packaging workflow
; verifies the interpreter DLL hashes match before building the installer.
[Files]
Source: "{#AppSource}\*"; \
    DestDir: "{app}"; \
    Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#CliSource}\*"; \
    DestDir: "{app}"; \
    Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{#MyAppName} CLI"; \
    Filename: "{app}\{#MyAppCliName}"; \
    Parameters: "--help"
Name: "{autodesktop}\{#MyAppName}"; \
    Filename: "{app}\{#MyAppExeName}"; \
    Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; \
    Description: "{cm:LaunchProgram,{#MyAppName}}"; \
    Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
