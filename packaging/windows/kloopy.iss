; Inno Setup script for Kloopy-Setup.exe. Run through build.ps1, which passes
; /DAppVersion=... and /DSourceDir=<PyInstaller output folder>.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "build\dist\Kloopy"
#endif
#ifndef OutputDir
  #define OutputDir "build\installer"
#endif

[Setup]
AppId={{6A1F3C2E-8F4B-4E9A-9C1D-6B5E2A7F4D10}
AppName=Kloopy
AppVersion={#AppVersion}
AppVerName=Kloopy {#AppVersion}
AppPublisher=Kloopy project
AppPublisherURL=https://github.com/tripbe/kloopy
AppSupportURL=https://github.com/tripbe/kloopy/issues
DefaultDirName={autopf}\Kloopy
DefaultGroupName=Kloopy
DisableProgramGroupPage=yes
; Installs for the current user without admin rights; the dialog offers all users
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\..\LICENSE
OutputDir={#OutputDir}
OutputBaseFilename=Kloopy-Setup-{#AppVersion}
SetupIconFile=build\kloopy.ico
UninstallDisplayIcon={app}\Kloopy.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
; On an update the tasks below start unticked: a ticked one from the first install would switch start at
; sign-in on again after the user has switched it off. Unticked leaves everything as it is.
UsePreviousTasks=no

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "autostart"; Description: "Start Kloopy in the system tray when I sign in"; GroupDescription: "Other:"; Flags: unchecked
Name: "hudstart"; Description: "Start the on-screen gesture guide when I sign in"; GroupDescription: "Other:"; Flags: unchecked

; Inno never removes files a newer installer no longer has: clear the app's own folder first, so an
; update can't leave an older UF2 behind to be flashed, or mix old libraries with new ones.
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Kloopy"; Filename: "{app}\Kloopy.exe"
Name: "{autodesktop}\Kloopy"; Filename: "{app}\Kloopy.exe"; Tasks: desktopicon
Name: "{userstartup}\Kloopy"; Filename: "{app}\Kloopy.exe"; Parameters: "--tray"; Tasks: autostart

; The guide's autostart is the same Run value its settings dialog writes
; (platform_support.set_autostart), so the dialog's "Start the guide when I log in"
; shows and can undo what the installer did. Removed on uninstall either way: the
; program it starts is gone.
[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "kloopy-hud"; ValueData: """{app}\Kloopy.exe"" --hud"; Tasks: hudstart
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "kloopy-hud"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\Kloopy.exe"; Description: "{cm:LaunchProgram,Kloopy}"; Flags: nowait postinstall skipifsilent

; Files in use would stay behind, and the guide would go on running without its program. Setup itself
; closes both (CloseApplications); the uninstaller can't, so it asks.
[Code]
function InitializeUninstall(): Boolean;
begin
  Result := True;
  while Result and CheckForMutexes('KloopyRunning') do
    Result := SuppressibleMsgBox('Kloopy or its gesture guide is still running. Quit both from their icons in the '
      + 'system tray, then choose OK.', mbError, MB_OKCANCEL, IDCANCEL) = IDOK;
end;

; Settings, profiles and backups in %APPDATA%\kloopy are the user's data and stay on uninstall.
[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\kloopy\firmware"
