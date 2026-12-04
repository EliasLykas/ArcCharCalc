; Inno Setup script: turns the PyInstaller folder into ArcCharCalc-<version>-Setup.exe. Called by build.ps1, which passes
;   /DAppVersion=<version from pyproject.toml>  /DOut=<build output folder, holds dist\ArcCharCalc and arccharcalc.ico>
; Installs for the current user only (no administrator rights): %LOCALAPPDATA%\Programs\ArcCharCalc.
; Shown name: Arc Characteristics Calculator; file and folder names stay ArcCharCalc (no spaces in paths).
; A newer Setup run over an older install replaces it (same AppId). Databases and data are never inside {app}.

[Setup]
; Never change AppId: it is how a new Setup finds the installed version.
AppId={{ECFBF7D0-2436-46A9-A59C-04B6285BB6A3}
AppName=Arc Characteristics Calculator
AppVersion={#AppVersion}
AppVerName=Arc Characteristics Calculator {#AppVersion}
DefaultDirName={autopf}\ArcCharCalc
DefaultGroupName=Arc Characteristics Calculator
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#Out}
OutputBaseFilename=ArcCharCalc-{#AppVersion}-Setup
SetupIconFile={#Out}\arccharcalc.ico
UninstallDisplayIcon={app}\ArcCharCalc.exe
; Tell Explorer to reload icons after install: the .exe path stays the same, so it would keep showing a cached old icon.
ChangesAssociations=yes
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; On an update: remove the old libraries first, so no file of the previous version is left behind.
Type: filesandordirs; Name: "{app}\_internal"
; Shortcuts of 0.1.0 builds, named ArcCharCalc before the full name was used.
Type: files; Name: "{autoprograms}\ArcCharCalc.lnk"
Type: files; Name: "{autodesktop}\ArcCharCalc.lnk"

[Files]
Source: "{#Out}\dist\ArcCharCalc\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Arc Characteristics Calculator"; Filename: "{app}\ArcCharCalc.exe"
Name: "{autodesktop}\Arc Characteristics Calculator"; Filename: "{app}\ArcCharCalc.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ArcCharCalc.exe"; Description: "{cm:LaunchProgram,Arc Characteristics Calculator}"; Flags: nowait postinstall skipifsilent
