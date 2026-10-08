@echo off
chcp 65001 > nul
REM NextFrame - build the portable Windows release (double-click to run)
REM
REM Produces release\NextFrame-<version>-win64\ plus a .zip beside it.
REM The result runs on a Windows machine with no Python and no Node.js.

cd /d "%~dp0"

echo.
echo   NextFrame release builder
echo.

where node >nul 2>nul
if errorlevel 1 (
    echo   [ERROR] Node.js not found on PATH.
    echo   Node is needed to BUILD the release ^(not to run it^).
    echo.
    pause
    exit /b 1
)

if not exist "server\.venv\Scripts\python.exe" (
    echo   Python venv missing. Run start-all.bat once first.
    echo.
    pause
    exit /b 1
)

set "PS=pwsh"
where pwsh >nul 2>nul
if errorlevel 1 set "PS=powershell"

%PS% -NoProfile -ExecutionPolicy Bypass -File "%~dp0build-release.ps1"
set "RC=%ERRORLEVEL%"

echo.
if not "%RC%"=="0" (
    echo   Build FAILED ^(exit %RC%^). See the output above.
) else (
    echo   Build finished. Look in the release\ folder.
)
echo.
pause
exit /b %RC%
