"""Capture one real tkinter frame of the ``fairy-eye`` pack.

`assets/fairy-eye/render-preview.py` renders the fixed preview sheets; this
tool is the variant for upgrade work: pick any clock, size, intensity,
glitch switch and expression state, then save (or upscale) a single frame.
Comparing "before" and "after" then only needs the same command with a new
output path.

It uses the real pack on a real ``tkinter.Canvas`` and screenshot-grabs it, so
Tk's hard edges and the colour-key approximations are exactly what the launcher
shows. Pillow and tkinter are only needed for previews, never at app runtime;
the DSH-bundled Python has both:

    "$env:USERPROFILE\\.dsh\\dsh-runtimes\\dsh-primary-runtime\\dependencies\\python\\python.exe" \\
        fairy-eye-upgrade\\tools\\capture_frame.py --state thinking --size 128 --out out.png

States
------
* ``idle``        — breathing / lash rotation / pulse
* ``thinking``    — busy=True (upper lid + glitch scheduler uses the busy cycle)
* ``comforting``  — hover=1.0
* ``blink``       — blinking=True (palette flash)
* ``transition``  — state_age=0.05, the two-burst switch glitch
* ``fault``       — jump to the first idle fault burst (threads or blocks) and
                    freeze ~20 ms into it; ``--pulse`` picks which pulse.

Examples
--------
    # 1:1 frame at 96 px, idle at t=0.42 s
    ... capture_frame.py --size 96 --clock 0.42 --out idle-96.png

    # 4× nearest-neighbour upscale so hard Tk edges stay visible
    ... capture_frame.py --size 56 --state fault --pulse 1 --scale 4 --out fault-56@4x.png

    # light desktop background
    ... capture_frame.py --size 160 --bg light --out light.png
"""

from __future__ import annotations

import argparse
import importlib.util
import math
import sys
import time
import types
from pathlib import Path

try:
    from PIL import Image, ImageGrab
except ImportError:  # pragma: no cover - preview tooling only
    sys.exit("Pillow is required to capture frames (the DSH Python has it).")

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "server"
ORIGIN = (80, 80)  # top-left of the temporary 1:1 window on screen
BG = {"dark": "#0b1020", "light": "#dfe4ec"}
PALETTE = {
    "bg": "#181825", "surface": "#1e1e2e", "border": "#313244",
    "chip_bg": "#313244", "divider": "#313244", "text": "#cdd6f4",
    "dim": "#9399b2", "faint": "#6c7086", "accent": "#89b4fa",
    "error": "#f38ba8", "ok": "#a6e3a1",
}


def load_pack():
    """Import ``attach.packs.fairy_eye`` without pulling in the FastAPI app."""
    for name, path in (
        ("attach", SERVER / "attach"),
        ("attach.packs", SERVER / "attach" / "packs"),
    ):
        package = types.ModuleType(name)
        package.__path__ = [str(path)]
        sys.modules[name] = package
    for name, path in (
        ("attach.colors", SERVER / "attach" / "colors.py"),
        ("attach.packs.base", SERVER / "attach" / "packs" / "base.py"),
    ):
        spec = importlib.util.spec_from_file_location(name, str(path))
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    spec = importlib.util.spec_from_file_location(
        "attach.packs.fairy_eye", str(SERVER / "attach" / "packs" / "fairy_eye.py")
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["attach.packs.fairy_eye"] = module
    spec.loader.exec_module(module)
    return module


def fault_clock(pack, mode: str, pulse: int) -> tuple[float, int]:
    """First clock time inside an idle fault burst of the requested mode."""
    step = 0.01
    for index in range(2000):
        clock = index * step
        cycle_len = pack._FAULT_CYCLE_IDLE
        cycle = int(clock // cycle_len)
        in_cycle = clock - cycle * cycle_len
        start = 1.9 + pack._rand(cycle * 3.7 + 1.0) * 1.7
        if not start <= in_cycle <= start + pack._FAULT_LENGTH:
            continue
        fault_pulse = int((in_cycle - start) / pack._FAULT_PULSE)
        current = "blocks" if (cycle + fault_pulse) % 2 else "threads"
        if current == mode and fault_pulse >= pulse:
            return clock + pulse * pack._FAULT_PULSE * 0.5, fault_pulse
    raise SystemExit(f"no {mode} fault found in the idle schedule")


def render_frame(pack, size: int, clock: float, *, state: str, intensity: float,
                 glitch: bool, bg: str) -> Image.Image:
    import tkinter as tk

    root = tk.Tk()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.geometry(f"{size}x{size}+{ORIGIN[0]}+{ORIGIN[1]}")
    canvas = tk.Canvas(
        root, width=size, height=size, bg=BG[bg], highlightthickness=0
    )
    canvas.pack()
    root.update()

    busy = state in ("thinking", "fault-busy")
    hover = 1.0 if state == "comforting" else 0.0
    state_age = 0.05 if state == "transition" else 999.0
    canvas.delete("all")
    pack.FairyEyePack().draw(pack.PackContext(
        canvas=canvas, size=size, palette=PALETTE, theme="dark",
        phase=clock * 2.1667 % (2 * math.pi), busy=busy, hover=hover,
        pressed=False, blinking=state == "blink", clock=clock,
        state_age=state_age, intensity=intensity, glitch=glitch,
    ))
    root.update()
    time.sleep(0.06)
    root.update()
    x, y = ORIGIN
    image = ImageGrab.grab(bbox=(x, y, x + size, y + size))
    root.destroy()
    return image


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", type=int, default=96,
                        help="icon diameter in px (32–256)")
    parser.add_argument("--clock", type=float, default=0.42,
                        help="free-running seconds handed to PackContext.clock")
    parser.add_argument("--state", default="idle",
                        choices=["idle", "thinking", "comforting", "blink",
                                 "transition", "fault", "fault-busy"])
    parser.add_argument("--mode", default="threads", choices=["threads", "blocks"],
                        help="fault mode for --state fault")
    parser.add_argument("--pulse", type=int, default=1,
                        help="which fault pulse to freeze (0-based)")
    parser.add_argument("--intensity", type=float, default=1.0,
                        help="animation intensity 0.4–1.6")
    parser.add_argument("--no-glitch", action="store_true",
                        help="pass glitch=False (fault switch off)")
    parser.add_argument("--bg", default="dark", choices=["dark", "light"])
    parser.add_argument("--scale", type=int, default=1,
                        help="nearest-neighbour upscale factor (keeps Tk edges)")
    parser.add_argument("--out", required=True, help="output PNG path")
    args = parser.parse_args(argv)

    if not 32 <= args.size <= 256:
        parser.error("--size must be within 32–256")
    if not 0.4 <= args.intensity <= 1.6:
        parser.error("--intensity must be within 0.4–1.6")

    pack = load_pack()
    clock = args.clock
    state = args.state
    if state == "fault":
        clock, _ = fault_clock(pack, args.mode, max(0, args.pulse))
        state = "idle"
    image = render_frame(
        pack, args.size, clock, state=state,
        intensity=args.intensity, glitch=not args.no_glitch, bg=args.bg,
    )
    if args.scale > 1:
        image = image.resize(
            (image.width * args.scale, image.height * args.scale), Image.NEAREST
        )
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    image.save(target)
    print(f"wrote {target} ({image.width}×{image.height})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
