"""Restart helper — kills old backend and starts a fresh instance."""

import os
import sys
import time
import subprocess
from pathlib import Path


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8001
    server_dir = Path(__file__).resolve().parent.parent
    venv_python = server_dir / ".venv" / "Scripts" / "python.exe"

    # Wait for old process to exit
    time.sleep(1.5)

    # Kill anything still on the port
    for _ in range(5):
        try:
            result = subprocess.run(
                ["netstat", "-ano"], capture_output=True, text=True, timeout=5
            )
            for line in result.stdout.splitlines():
                if f":{port}" in line and "LISTENING" in line:
                    parts = line.strip().split()
                    pid = int(parts[-1])
                    if pid not in (os.getpid(), 0, 4):
                        print(f"Killing PID={pid} on port {port}")
                        subprocess.run(["taskkill", "/F", "/PID", str(pid)],
                                      capture_output=True)
                        break
        except Exception:
            pass
        time.sleep(0.5)

    # Start new backend
    print(f"Starting backend on port {port}...")
    subprocess.Popen(
        [str(venv_python), "-m", "uvicorn", "main:app",
         "--host", "127.0.0.1", "--port", str(port), "--reload"],
        cwd=str(server_dir),
    )
    print("Backend started.")


if __name__ == "__main__":
    main()
