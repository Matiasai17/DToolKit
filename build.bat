@echo off
rem ===================================================================
rem  MToolBar - genera el instalador y la version portable.
rem  Doble click y esperar unos minutos. Deja en la carpeta dist:
rem
rem    MToolBar-Setup-X.Y.Z.exe   instalador (necesita Inno Setup 6)
rem    MToolBar-Portable.exe      un solo archivo, sin instalar
rem
rem  Que entra en el paquete: MToolBar.spec
rem  Que hace el instalador:  instalador.iss
rem ===================================================================
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo  Falta el entorno. Corre primero run.bat una vez.
    pause
    exit /b 1
)

echo.
echo  [1/5] Instalando PyInstaller si hace falta...
".venv\Scripts\python.exe" -m pip install -q --upgrade pyinstaller
if errorlevel 1 goto error

echo.
echo  [2/5] Generando el icono desde app.svg...
".venv\Scripts\python.exe" "utiles\generar_ico.py"
if errorlevel 1 goto error

echo.
echo  [3/5] Empaquetando...
if exist "dist" rmdir /s /q "dist"
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean "MToolBar.spec"
if errorlevel 1 goto error

echo.
echo  [4/5] Comprobando que los dos ejecutables funcionen...
rem  start /wait es necesario: cmd no espera a un programa sin consola.
start "" /wait "dist\MToolBar\MToolBar.exe" --autoprueba
if errorlevel 1 goto autoprueba_mal
start "" /wait "dist\MToolBar-Portable.exe" --autoprueba
if errorlevel 1 goto autoprueba_mal
type "dist\autoprueba.txt"

echo.
echo  [5/5] Armando el instalador...
set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" goto sin_inno
"%ISCC%" /Q "instalador.iss"
if errorlevel 1 goto error

echo.
echo  ======================================================
echo   Listo. En la carpeta dist:
dir /b "dist\*.exe"
echo  ======================================================
echo.
pause
exit /b 0

:sin_inno
echo.
echo  El portable quedo listo (dist\MToolBar-Portable.exe), pero para armar
echo  el instalador falta Inno Setup 6. Se instala con:
echo.
echo     winget install JRSoftware.InnoSetup --scope user
echo.
pause
exit /b 1

:autoprueba_mal
echo.
echo  OJO: un ejecutable no paso la autoprueba. No lo distribuyas.
echo.
if exist "dist\MToolBar\autoprueba.txt" type "dist\MToolBar\autoprueba.txt"
if exist "dist\autoprueba.txt" type "dist\autoprueba.txt"
pause
exit /b 1

:error
echo.
echo  Hubo un error. Mira los mensajes de arriba.
echo.
pause
exit /b 1
