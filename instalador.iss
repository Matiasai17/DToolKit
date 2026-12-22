; ===================================================================
;  Instalador de MToolBar (Inno Setup 6). Lo corre build.bat solo.
;
;  - Se instala por usuario: NO pide permisos de administrador.
;  - Toma la version del ejecutable ya empaquetado (sale de
;    mtoolbar/__init__.py), asi que aca no hay que cambiarla.
; ===================================================================

#define Nombre "MToolBar"
#define Exe "MToolBar.exe"
#define Version GetStringFileInfo("dist\MToolBar\" + Exe, "ProductVersion")

[Setup]
; AppId identifica a la app para actualizar y desinstalar: no cambiarlo nunca.
AppId={{6E0B7C52-3B0C-4C0B-9A55-6D2F8B1E7A41}
AppName={#Nombre}
AppVersion={#Version}
AppVerName={#Nombre} {#Version}
AppPublisher=Matias Medrano
AppPublisherURL=https://github.com/Matiasai17/DToolKit
VersionInfoVersion={#Version}
DefaultDirName={autopf}\{#Nombre}
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
; Windows 10 (1809) o mas nuevo, de 64 bits.
MinVersion=10.0.17763
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=dist
OutputBaseFilename={#Nombre}-Setup-{#Version}
SetupIconFile=mtoolbar\recursos\iconos\app.ico
UninstallDisplayIcon={app}\{#Exe}
UninstallDisplayName={#Nombre}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=no

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "inicio"; Description: "Iniciar {#Nombre} junto con Windows"; Check: PrimeraInstalacion
Name: "escritorio"; Description: "Crear un acceso directo en el escritorio"; Flags: unchecked

[InstallDelete]
; Al actualizar, saca las librerias de la version anterior.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\MToolBar\*"; DestDir: "{app}"; Excludes: "autoprueba.txt"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#Nombre}"; Filename: "{app}\{#Exe}"
Name: "{autodesktop}\{#Nombre}"; Filename: "{app}\{#Exe}"; Tasks: escritorio

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#Nombre}"; ValueData: """{app}\{#Exe}"""; Tasks: inicio

[Run]
Filename: "{app}\{#Exe}"; Description: "Abrir {#Nombre} ahora"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: files; Name: "{app}\autoprueba.txt"
Type: filesandordirs; Name: "{localappdata}\{#Nombre}"

[Code]
{ La opcion "Iniciar con Windows" solo se ofrece la primera vez: al actualizar
  se respeta lo que la persona haya elegido despues en Ajustes. }
function PrimeraInstalacion: Boolean;
begin
  Result := not RegKeyExists(HKCU,
    'Software\Microsoft\Windows\CurrentVersion\Uninstall\{6E0B7C52-3B0C-4C0B-9A55-6D2F8B1E7A41}_is1');
end;

{ La app vive en la bandeja, sin ventanas: hay que cerrarla para poder
  reemplazar o borrar sus archivos. }
procedure CerrarApp;
var
  Codigo: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#Exe}', '', SW_HIDE,
    ewWaitUntilTerminated, Codigo);
  Sleep(500);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  CerrarApp;
  Result := '';
end;

procedure CurUninstallStepChanged(Paso: TUninstallStep);
begin
  if Paso = usUninstall then
    CerrarApp;
  if Paso = usPostUninstall then
  begin
    { Las capturas guardadas en Imagenes NO se borran. }
    RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', '{#Nombre}');
    RegDeleteKeyIncludingSubkeys(HKCU, 'Software\{#Nombre}');
  end;
end;
