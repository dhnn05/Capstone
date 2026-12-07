@echo off
setlocal
cd /d "%~dp0"
if not exist "engine.py" goto wrong_folder
if not exist "dashboard.py" goto wrong_folder
if exist ".venv\Scripts\python.exe" goto dot_venv
if exist "venv\Scripts\python.exe" goto venv
where python >nul 2>&1
if errorlevel 1 goto py_launcher
python dashboard.py %*
goto finished

:dot_venv
".venv\Scripts\python.exe" dashboard.py %*
goto finished

:venv
"venv\Scripts\python.exe" dashboard.py %*
goto finished

:py_launcher
where py >nul 2>&1
if errorlevel 1 goto no_python
py -3 dashboard.py %*
goto finished

:wrong_folder
echo Ekstrak seluruh paket sebelum menjalankan berkas ini.
pause
exit /b 1

:no_python
echo Python belum ditemukan. Buka terminal dengan environment yang biasa dipakai untuk chatbot.
pause
exit /b 1

:finished
set "k99_dashboard_exit=%ERRORLEVEL%"
if not "%k99_dashboard_exit%"=="0" (
    echo Server demo berhenti dengan error. Periksa pesan di atas.
    pause
)
exit /b %k99_dashboard_exit%
