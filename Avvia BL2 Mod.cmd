@echo off
setlocal
set "PYDIR="
for %%V in (3.14 3.13 3.12) do (
    if not defined PYDIR if exist "%LocalAppData%\Python\pythoncore-%%V-64\pythonw.exe" set "PYDIR=%LocalAppData%\Python\pythoncore-%%V-64"
    if not defined PYDIR if exist "%UserProfile%\AppData\Local\Python\pythoncore-%%V-64\pythonw.exe" set "PYDIR=%UserProfile%\AppData\Local\Python\pythoncore-%%V-64"
)
for %%V in (314 313 312) do (
    if not defined PYDIR if exist "%LocalAppData%\Programs\Python\Python%%V\pythonw.exe" set "PYDIR=%LocalAppData%\Programs\Python\Python%%V"
    if not defined PYDIR if exist "%ProgramFiles%\Python%%V\pythonw.exe" set "PYDIR=%ProgramFiles%\Python%%V"
)
if not defined PYDIR (
    echo Python non trovato nelle cartelle standard.
    echo Apri questa cartella nel terminale e usa il tuo Python con Tk.
    echo python -I -B app
    pause
    exit /b 1
)
if not exist "%~dp0app\__main__.py" (
    echo Estrai l'intera cartella di BL2 Mod prima dell'avvio.
    pause
    exit /b 1
)
if /I "%~1"=="--check" goto check
start "" "%PYDIR%\pythonw.exe" -I -B -X utf8 "%~dp0app"
exit /b
:check
"%PYDIR%\python.exe" -I -B -X utf8 "%~dp0app" --check
exit /b %errorlevel%
