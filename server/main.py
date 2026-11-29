"""NextFrame backend server — FastAPI entry point.

In a portable bundle this module is also the executable's entry point: it serves
the prebuilt frontend on the same origin as the API, so one process and one port
is the whole application. Run ``python main.py`` to start it directly.
"""

import logging
import os
import sys
from pathlib import Path

# Imported first on purpose: it pins TIKTOKEN_CACHE_DIR and resolves the
# writable/resource roots that everything else below depends on.
import runtime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

# Build the writable layout, then seed .env from the bundled .env.example, so a
# first run has an editable config file on disk before anything reads it.
# In a bundle that file sits next to NextFrame.exe; in a checkout, at the root.
runtime.ensure_writable_layout()

from services.env_service import ensure_env  # noqa: E402  (needs the layout above)

ensure_env()

try:
    from dotenv import load_dotenv

    _env_path = runtime.env_file()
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
from routers.attach_router import router as attach_router
from routers.scrap_router import router as scrap_router
from routers.event_tree_router import router as event_tree_router

import attach

VERSION = "0.3.13-beta"

app = FastAPI(
    title="NextFrame API",
    description="Backend service for the NextFrame writing assistant",
    version=VERSION,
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
app.include_router(attach_router)
app.include_router(scrap_router)
app.include_router(event_tree_router)


# ── 挂载运行 (attach): web-trigger bookkeeping ──────────────────────────────
# Every in-app hint/generate request records a timestamp, so the global
# hotkey can stand aside when the web UI itself is handling F2 (站内让位) —
# otherwise one keypress would open two prediction cards.
_PREDICTION_PATH_PREFIXES = ("/api/hint", "/api/generate")
_HINT_PATH_PREFIXES = _PREDICTION_PATH_PREFIXES  # historical name, tests use it


@app.middleware("http")
async def _note_web_prediction(request, call_next):
    """Record in-app predictions and drive the launcher icon's busy animation.

    The hook (worker) is told when a prediction starts *and* when its response
    body is finished streaming, so the floating icon animates for normal web
    predictions too — not just for mount-run pipelines. Wrapping the body
    iterator (instead of only the handler) keeps SSE hints busy until the
    last frame, which is exactly how long the model is generating.
    """
    if not request.url.path.startswith(_PREDICTION_PATH_PREFIXES):
        return await call_next(request)

    attach.note_web_trigger()
    attach.note_web_prediction_start()
    try:
        response = await call_next(request)
    except Exception:
        attach.note_web_prediction_end()
        raise

    body_iterator = getattr(response, "body_iterator", None)
    if body_iterator is None:  # pragma: no cover - BaseHTTPMiddleware wraps all
        attach.note_web_prediction_end()
        return response

    async def _tracked_body():
        try:
            async for chunk in body_iterator:
                yield chunk
        finally:
            attach.note_web_prediction_end()

    response.body_iterator = _tracked_body()
    return response


@app.on_event("startup")
async def _start_attach() -> None:
    """Bring up 挂载运行 and the floating launcher icon.

    Both are independent: the icon starts whenever it is enabled, even with
    the global hotkey off. Fires for every serving mode (dev uvicorn --reload
    and the frozen exe alike); failures are logged, never fatal — the app
    works without either.
    """
    try:
        from services.config_service import load_config

        attach.start(load_config())
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("挂载运行启动失败")


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "app": "nextframe",
        "version": VERSION,
        "pid": os.getpid(),
        "frozen": runtime.IS_FROZEN,
        "root": str(runtime.writable_root()),
    }


def _schedule_exit(delay: float = 0.6) -> None:
    """Terminate the process once the current response has had time to flush.

    Factored out so tests can replace it wholesale — letting a real thread call
    ``os._exit`` would kill the test runner.
    """
    import threading
    import time

    def _exit():
        time.sleep(delay)
        os._exit(0)

    threading.Thread(target=_exit, daemon=True).start()


@app.post("/api/shutdown")
async def shutdown():
    """Restart the backend: relaunch the executable, or the dev uvicorn process."""
    import subprocess

    if runtime.IS_FROZEN:
        # Relaunch the same exe. NEXTFRAME_RESTART tells it to wait for the port
        # instead of concluding "already running", and we skip the browser so a
        # restart does not spawn a second tab.
        env = {**os.environ, "NEXTFRAME_RESTART": "1", "NEXTFRAME_NO_BROWSER": "1"}
        creationflags = 0
        if sys.platform == "win32":
            creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        try:
            subprocess.Popen(
                [sys.executable],
                cwd=str(runtime.writable_root()),
                env=env,
                creationflags=creationflags,
                close_fds=True,
            )
        except OSError:
            pass
    else:
        server_dir = Path(__file__).resolve().parent
        script = server_dir / "restart.py"
        python = server_dir / ".venv" / "Scripts" / "python.exe"
        if script.exists() and python.exists():
            subprocess.Popen(
                [str(python), str(script), str(_server_port())],
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )

    # Let the replacement get going, then release the port.
    _schedule_exit(0.8)
    return {"status": "restarting"}


@app.post("/api/quit")
async def quit_server():
    """Shut down for good.

    A windowed build has no console and no window of its own, so without this
    the only way to stop it is Task Manager. The bundled frontend exposes it as
    a ⏻ button in the status bar. Distinct from /api/shutdown, which relaunches.
    """
    # Give the response time to reach the browser before the socket dies.
    _schedule_exit(0.6)
    return {"status": "quitting"}


# ── Static frontend ──────────────────────────────────────────────────────────
# Mounted last so /api/* keeps precedence. The bundle ships a prebuilt
# frontend/dist, which means the target machine needs neither Node nor Vite.
_frontend = runtime.frontend_dist()
if _frontend.is_dir():
    app.mount("/", StaticFiles(directory=str(_frontend), html=True), name="frontend")


# ── Server lifecycle ─────────────────────────────────────────────────────────

def _server_port() -> int:
    try:
        return int(os.environ.get("NEXTFRAME_PORT", "8001"))
    except ValueError:
        return 8001


def _probe(host: str, port: int, path: str, timeout: float) -> dict | None:
    """GET a local URL, bypassing any system proxy."""
    import json
    import urllib.request

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://{host}:{port}{path}", timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


def _is_nextframe_running(host: str, port: int) -> bool:
    payload = _probe(host, port, "/api/health", 1.0)
    return bool(payload and payload.get("app") == "nextframe")


def _port_accepting(host: str, port: int) -> bool:
    import socket

    try:
        with socket.create_connection((host, port), timeout=0.4):
            return True
    except OSError:
        return False


def _open_browser_when_ready(host: str, port: int, timeout: float = 30.0) -> None:
    import time
    import webbrowser

    url = f"http://{host}:{port}/"
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _is_nextframe_running(host, port):
            try:
                dispatched = webbrowser.open(url)
            except Exception as exc:  # noqa: BLE001 — never kill the server for this
                print(f"[nextframe] could not open a browser: {exc}")
                return

            # webbrowser can come up empty on a machine with no registered
            # default browser; the shell handler still knows what to do.
            if not dispatched and sys.platform == "win32":
                try:
                    os.startfile(url)  # type: ignore[attr-defined]
                    dispatched = True
                except OSError as exc:
                    print(f"[nextframe] shell fallback failed: {exc}")

            # Printed to the log so a user whose default browser is misconfigured
            # can see the URL the app tried to open.
            print(f"[nextframe] opening {url} (dispatched={dispatched})")
            return
        time.sleep(0.3)
    print(f"[nextframe] server not ready in {timeout:.0f}s; open {url} manually")


def run_server() -> None:
    """Serve the API (and the bundled frontend) until interrupted."""
    import multiprocessing
    import threading
    import time

    import uvicorn

    multiprocessing.freeze_support()
    runtime.ensure_writable_layout()

    host = os.environ.get("NEXTFRAME_HOST", "127.0.0.1")
    port = _server_port()
    restarting = os.environ.pop("NEXTFRAME_RESTART", "") == "1"
    open_browser = os.environ.pop("NEXTFRAME_NO_BROWSER", "") != "1"

    # A second double-click should surface the running instance, not die on a
    # busy port.
    if not restarting and _is_nextframe_running(host, port):
        if open_browser:
            import webbrowser

            webbrowser.open(f"http://{host}:{port}/")
        return

    # On restart the old process is still releasing the socket.
    if restarting:
        deadline = time.time() + 20.0
        while _port_accepting(host, port) and time.time() < deadline:
            time.sleep(0.4)

    if open_browser:
        threading.Thread(
            target=_open_browser_when_ready, args=(host, port), daemon=True
        ).start()

    # uvicorn's default logging config resolves sys.stderr when it runs, which
    # by now points at logs/nextframe.log in a windowed build.
    uvicorn.run(app, host=host, port=port, access_log=False)


if __name__ == "__main__":
    # --console: keep a visible cmd window (launched by 控制台.bat). Closing that
    # window quits, which is the familiar way out. Otherwise a windowed build
    # sends output to logs/nextframe.log instead.
    if runtime.console_mode_requested():
        if runtime.attach_console():
            # Printed by Python, not by a .bat: cmd.exe cannot safely carry
            # non-ASCII text in a batch file, so the guidance lives here where
            # `chcp 65001` plus UTF-8 output makes it render properly.
            print("下一帧 · NextFrame  —  控制台模式")
            print("=" * 58)
            print("  · 关闭本窗口，或按 Ctrl+C，即可退出程序")
            print("  · 网页界面右下角状态栏最右侧的电源按钮同样可以退出")
            print("  · 运行日志实时显示在下方")
            print("=" * 58)
            print()
        else:
            runtime.setup_file_logging()
    else:
        runtime.setup_file_logging()

    run_server()
