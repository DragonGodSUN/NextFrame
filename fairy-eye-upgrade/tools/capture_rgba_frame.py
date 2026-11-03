"""Capture one RGBA frame of the Pillow ``fairy-eye`` renderer (upgrade M1).

The RGBA counterpart of ``capture_frame.py``: same states / options, but the
frame comes from ``attach.render.fairy_eye_rgba`` (true alpha, no Tk, no
screenshot grab — the PNG *is* the artwork, transparency included).

    "$env:USERPROFILE\\.dsh\\...\\python.exe" fairy-eye-upgrade\\tools\\capture_rgba_frame.py `
        --size 96 --clock 0.42 --out tmp/rgba-idle.png

``--scale`` upscales with LANCZOS (alpha-smooth edges stay smooth, unlike the
Tk tool's NEAREST). ``--pad`` extends the stage with transparent room for the
pulse ring / halo field (stage units per side, default 0 = Tk window framing).
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
import types
from pathlib import Path

try:
    from PIL import Image
except ImportError:  # pragma: no cover - tooling only
    sys.exit("Pillow is required (use the DSH Python or the server venv).")

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "server"


def load_renderer():
    """Import ``attach.render.fairy_eye_rgba`` without the FastAPI app."""
    attach = types.ModuleType("attach")
    attach.__path__ = [str(SERVER / "attach")]
    sys.modules["attach"] = attach
    colors_spec = importlib.util.spec_from_file_location(
        "attach.colors", str(SERVER / "attach" / "colors.py")
    )
    colors = importlib.util.module_from_spec(colors_spec)
    sys.modules["attach.colors"] = colors
    colors_spec.loader.exec_module(colors)

    packs = types.ModuleType("attach.packs")
    packs.__path__ = [str(SERVER / "attach" / "packs")]
    sys.modules["attach.packs"] = packs
    for name in ("base", "fairy_eye"):
        spec = importlib.util.spec_from_file_location(
            f"attach.packs.{name}", str(SERVER / "attach" / "packs" / f"{name}.py")
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[f"attach.packs.{name}"] = module
        spec.loader.exec_module(module)

    render = types.ModuleType("attach.render")
    render.__path__ = [str(SERVER / "attach" / "render")]
    sys.modules["attach.render"] = render
    spec = importlib.util.spec_from_file_location(
        "attach.render.fairy_eye_rgba",
        str(SERVER / "attach" / "render" / "fairy_eye_rgba.py"),
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["attach.render.fairy_eye_rgba"] = module
    spec.loader.exec_module(module)
    return module


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", type=int, default=96,
                        help="icon diameter in px (32–256)")
    parser.add_argument("--clock", type=float, default=0.42,
                        help="free-running seconds handed to the renderer")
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
    parser.add_argument("--supersample", type=int, default=2, choices=[1, 2, 3, 4])
    parser.add_argument("--pad", type=float, default=0.0,
                        help="transparent stage margin per side (stage units)")
    parser.add_argument("--scale", type=int, default=1,
                        help="LANCZOS upscale factor for inspection")
    parser.add_argument("--out", required=True, help="output PNG path")
    args = parser.parse_args(argv)

    if not 32 <= args.size <= 256:
        parser.error("--size must be within 32–256")
    if not 0.4 <= args.intensity <= 1.6:
        parser.error("--intensity must be within 0.4–1.6")

    module = load_renderer()
    clock, state = args.clock, args.state
    if state == "fault":
        clock = module.fault_clock(args.mode, max(0, args.pulse))
        state = "idle"
    if state == "fault-busy":
        clock = module.fault_clock(args.mode, max(0, args.pulse), busy=True)
        state = "thinking"

    renderer = module.FairyEyeRenderer(
        args.size, supersample=args.supersample, pad=args.pad,
    )
    image = renderer.render(
        clock=clock,
        busy=state == "thinking",
        hover=1.0 if state == "comforting" else 0.0,
        blinking=state == "blink",
        state_age=0.05 if state == "transition" else 999.0,
        intensity=args.intensity,
        glitch=not args.no_glitch,
    )
    if args.scale > 1:
        image = image.resize(
            (image.width * args.scale, image.height * args.scale), Image.LANCZOS,
        )
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    image.save(target)
    print(f"wrote {target} ({image.width}×{image.height})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
