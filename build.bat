@echo off
setlocal
cd /d "%~dp0"

set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

"%PY%" -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo [build] Installing PyInstaller...
    "%PY%" -m pip install --upgrade pyinstaller
    if errorlevel 1 goto :fail
)

"%PY%" -m PyInstaller --version >nul 2>&1
if errorlevel 1 goto :fail

echo [build] Running PyInstaller...
"%PY%" -m PyInstaller --clean -y build.spec
if errorlevel 1 goto :fail

echo.
echo [build] Done:
echo   %~dp0dist\DailyDiary\DailyDiary.exe
echo   %~dp0dist\DailyDiary\DailyDiaryTracker.exe
endlocal
exit /b 0

:fail
echo.
echo [build] FAILED
endlocal
exit /b 1
