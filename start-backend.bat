@echo off
chcp 65001 > nul
REM NextFrame - backend only

cd /d "%~dp0"

if not exist "server\.venv\Scripts\python.exe" (
    echo   Creating Python venv...
    cd server
    python -m venv .venv
    call .venv\Scripts\python.exe -m pip install -q -r requirements.txt
    cd ..
)

echo   Backend -^> http://127.0.0.1:8001
echo   API docs -^> http://127.0.0.1:8001/docs
echo.

cd server
call .venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8001 --reload
