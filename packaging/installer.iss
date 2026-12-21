; Inno Setup script for Choicer Voicer Dub-Pack Studio (Windows x64)
; Installs per-user without requiring Administrator privileges.

#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{8F5E720A-49D1-4D88-9F8A-4D7E3F02A6C1}
AppName=Choicer Voicer Dub-Pack Studio
AppVersion={#AppVersion}
AppPublisher=Choicer Voicer Dub-Pack Studio
DefaultDirName={localappdata}\Programs\ChoicerVoicerDubPackStudio
DefaultGroupName=Choicer Voicer Dub-Pack Studio
PrivilegesRequired=lowest
OutputDir=..\dist\installer
OutputBaseFilename=ChoicerVoicerDubPackStudio-Windows-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\ChoicerVoicerDubPackStudio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Choicer Voicer Dub-Pack Studio"; Filename: "{app}\ChoicerVoicerDubPackStudio.exe"
Name: "{group}\Uninstall Choicer Voicer Dub-Pack Studio"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Choicer Voicer Dub-Pack Studio"; Filename: "{app}\ChoicerVoicerDubPackStudio.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ChoicerVoicerDubPackStudio.exe"; Description: "{cm:LaunchProgram,Choicer Voicer Dub-Pack Studio}"; Flags: nowait postinstall skipifsilent
