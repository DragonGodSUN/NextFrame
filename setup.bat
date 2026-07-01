@echo off
chcp 65001 > nul
REM NextFrame - one-time setup (install all dependencies)

cd /d "%~dp0"

echo.
echo   NextFrame Setup
echo   Installing all dependencies...
echo.

REM Python venv
if not exist "server\.venv" (
    echo   [1/4] Creating Python virtual environment...
    cd server
    python -m venv .venv
    call .venv\Scripts\python.exe -m pip install -r requirements.txt
    cd ..
) else (
    echo   [1/4] Python venv already exists
)

REM Root Node modules
echo   [2/4] Installing root Node dependencies...
call npm install --quiet 2>nul

REM Frontend
echo   [3/4] Installing frontend dependencies...
cd frontend
call npm install --quiet 2>nul
cd ..

REM Shared
echo   [4/4] Installing shared package...
cd shared
call npm install --quiet 2>nul
cd ..

echo.
echo   Setup complete!
echo   Run start-all.bat to launch.
echo.
pause
