[Setup]
AppName=Tulio Music
AppVersion=1.0.1
DefaultDirName={autopf}\Tulio Music
DefaultGroupName=Tulio Music
PrivilegesRequired=lowest
SetupIconFile=icono.ico
UninstallDisplayIcon={app}\TulioMusic.exe
OutputDir=Output
OutputBaseFilename=TulioMusic_Setup_v1.0.1
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Opciones adicionales:"

[Files]
Source: "dist\TulioMusic.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Tulio Music"; Filename: "{app}\TulioMusic.exe"
Name: "{autodesktop}\Tulio Music"; Filename: "{app}\TulioMusic.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\TulioMusic.exe"; Description: "Ejecutar Tulio Music ahora"; Flags: nowait postinstall skipifsilent