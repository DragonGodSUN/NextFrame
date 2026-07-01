@echo off
chcp 65001 > nul
REM NextFrame - one-click launcher (double-click to run)

echo.
echo   NextFrame v1.8 starting...
echo.

cd /d "%~dp0"

REM Check Python venv
if not exist "server\.venv\Scripts\python.exe" (
    echo   Creating Python venv...
    cd server
    python -m venv .venv
    call .venv\Scripts\python.exe -m pip install -q -r requirements.txt
    cd ..
)

REM Check Node modules
if not exist "node_modules\.bin\concurrently.cmd" (
    echo   Installing Node dependencies...
    call npm install --quiet 2>nul
)

echo   Backend  -^> http://127.0.0.1:8001
echo   Frontend -^> http://127.0.0.1:5173
echo.

call npm run dev
pause
