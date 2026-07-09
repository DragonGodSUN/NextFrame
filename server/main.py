"""NextFrame backend server — FastAPI entry point."""

import os
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Load .env file if present
try:
    from dotenv import load_dotenv
    _env_path = Path(__file__).resolve().parent.parent / ".env"
    if _env_path.exists():
        load_dotenv(_env_path)
except ImportError:
    pass

from routers.config_router import router as config_router
from routers.scan_router import router as scan_router
from routers.generate_router import router as generate_router
from routers.file_router import router as file_router
from routers.hint_router import router as hint_router
from routers.stream_router import router as stream_router
from routers.draft_router import router as draft_router
from routers.llm_router import router as llm_router
from routers.system_router import router as system_router
from routers.hints_router import router as hints_router
from routers.project_router import router as project_router
from routers.backup_router import router as backup_router
from routers.settings_router import router as settings_router

app = FastAPI(
    title="NextFrame API",
    description="Backend service for the NextFrame writing assistant",
    version="0.1.9-beta",
)

# Allow all local origins — this service binds to 127.0.0.1 only
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(config_router)
app.include_router(scan_router)
app.include_router(generate_router)
app.include_router(file_router)
app.include_router(hint_router)
app.include_router(stream_router)
app.include_router(draft_router)
app.include_router(llm_router)
app.include_router(system_router)
app.include_router(hints_router)
app.include_router(project_router)
app.include_router(backup_router)
app.include_router(settings_router)


@app.get("/api/health")
async def health():
    return {"status": "ok", "version": "0.1.9-beta", "pid": os.getpid()}


@app.post("/api/shutdown")
async def shutdown():
    """Schedule a clean restart via the restart helper script."""
    import subprocess, sys, threading, time
    server_dir = Path(__file__).resolve().parent
    script = server_dir / "restart.py"
    python = server_dir / ".venv" / "Scripts" / "python.exe"

    if script.exists() and python.exists():
        subprocess.Popen(
            [str(python), str(script), "8001"],
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )

    # Let script start, then gracefully exit
    def _exit():
        time.sleep(0.8)
        os._exit(0)
    threading.Thread(target=_exit, daemon=True).start()

    return {"status": "restarting"}
