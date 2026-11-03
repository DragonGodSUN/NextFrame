"""Live A1-hybrid smoke: show the real ball with the layered RGBA path.

Creates the actual ``_Ball`` (Tk hit window + Win32 layered visual window)
through the production code path, animates it for a few seconds, then grabs
the desktop region as proof of the alpha compositing — the M2 counterpart of
``layered_window_demo.py``'s screenshot, but driven by the shipped classes.

    server\\.venv\\Scripts\\python.exe fairy-eye-upgrade\\tools\\live_rgba_ball.py `
        --size 128 --duration 3 --state busy --out tmp\\live-proof.png

Set ``--mode tk`` to compare the legacy colour-key renderer side by side, or
``--no-screenshot`` to just check that nothing raises.
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "server"
ORIGIN = (80, 80)


def load_overlay():
    """Import ``attach.overlay`` without pulling in the FastAPI app.

    ``attach/__init__.py`` imports ``attach.worker`` → config/LLM stack, so a
    bare ``attach`` package is registered first; every submodule then loads
    from disk through the normal import machinery (their own ``__init__``s are
    lightweight).
    """
    import importlib

    attach = types.ModuleType("attach")
    attach.__path__ = [str(SERVER / "attach")]
    sys.modules["attach"] = attach
    for name in (
        "attach.colors", "attach.render", "attach.packs",
        "attach.layered", "attach.overlay",
    ):
        importlib.import_module(name)
    return sys.modules["attach.overlay"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", type=int, default=128)
    parser.add_argument("--duration", type=float, default=3.0)
    parser.add_argument("--state", default="busy", choices=["idle", "busy", "transition"])
    parser.add_argument("--mode", default="auto", choices=["auto", "tk"])
    parser.add_argument("--screenshot-at", type=float, default=1.2,
                        help="seconds in, when to grab the desktop region")
    parser.add_argument("--out", default="tmp/live-proof.png")
    args = parser.parse_args(argv)

    overlay = load_overlay()
    from PIL import ImageGrab

    import tkinter as tk

    root = tk.Tk()
    root.withdraw()

    ball = overlay._Ball(
        root, enqueue=lambda event: None, on_click=lambda: None,
        on_config=lambda patch: None, on_quit=lambda: None,
    )
    ball.handle({"type": "ball_show", "theme": "dark", "size": args.size,
                 "renderer": args.mode})
    if args.state == "busy":
        ball.handle({"type": "ball_state", "state": "busy"})

    grab_at = time.monotonic() + args.screenshot_at
    deadline = time.monotonic() + args.duration
    proof = None
    while time.monotonic() < deadline:
        root.update()
        if proof is None and time.monotonic() >= grab_at:
            m = overlay.margin_px(args.size, overlay._BALL_PAD) \
                if args.mode == "auto" else 0
            side = overlay.layered_size(args.size, overlay._BALL_PAD) \
                if args.mode == "auto" else args.size
            x, y = ball._pos[0] - m, ball._pos[1] - m
            proof = ImageGrab.grab(bbox=(x, y, x + side, y + side))
            proof.save(args.out)
            print(f"screenshot saved: {args.out} ({side}×{side} at {x},{y})",
                  flush=True)
        time.sleep(0.01)

    print(f"layered path used: {ball._layered is not None} "
          f"(mode={ball._renderer_mode}, failed={ball._layered_failed})")
    ball._teardown_layered()
    root.destroy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
