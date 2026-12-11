#ifndef AppVersion
  #define AppVersion "2.0.0"
#endif

[Setup]
AppId={{8D5357F0-A101-4E21-9A01-100000000002}
AppName=Traductor Local Offline (Suite IA)
AppVersion={#AppVersion}
AppPublisher=Suite IA Local (@deybar)
AppPublisherURL=https://deybar.github.io/Suite-IA-Local/
DefaultDirName={localappdata}\SuiteIALocal\apps\TraductorLocal
DefaultGroupName=Suite IA Local
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#OutputDir}
OutputBaseFilename=TraductorLocal-Setup-{#AppVersion}
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Crear acceso directo en el Escritorio"; GroupDescription: "Accesos directos:"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Traductor Local (Texto)"; Filename: "{app}\TraductorLocal.exe"
Name: "{group}\Desinstalar Traductor Local"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Traductor Local"; Filename: "{app}\TraductorLocal.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\TraductorLocal.exe"; Description: "Ejecutar Traductor Local"; Flags: nowait postinstall skipifsilent
