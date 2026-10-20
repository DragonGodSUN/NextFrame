"""Capture real tkinter frames of the ``fairy-eye`` animation pack.

The preview images in this folder are not mock-ups: they are screen grabs of a
live ``tkinter.Canvas`` running the actual pack outside the desktop launcher,
so they show exactly what the floating icon paints (including Tk's lack of
anti-aliasing).

Requirements (both are only needed to render previews, never at runtime):
``tkinter`` and Pillow. The DSH bundled Python has both:

    "C:/Users/<you>/.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/python/python.exe" \
        assets/fairy-eye/render-preview.py

Outputs: ``preview-states.png`` (six expression/fault states), ``preview-sizes.png``
(44–128 px, nearest-neighbour upscaled), ``preview-light.png`` (light desktop),
``preview-idle.gif`` and ``preview-thinking.gif``.
"""

import importlib.util
import math
import os
import sys
import time
import types
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont, ImageGrab
except ImportError:  # pragma: no cover - preview tooling only
    sys.exit("Pillow is required to render previews (tkinter comes with CPython).")

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "server"
OUT = ROOT / "assets" / "fairy-eye"
OUT.mkdir(parents=True, exist_ok=True)


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load_pack():
    """Load ``attach.packs.fairy_eye`` without importing the FastAPI app."""
    for name, path in (
        ("attach", SERVER / "attach"),
        ("attach.packs", SERVER / "attach" / "packs"),
    ):
        package = types.ModuleType(name)
        package.__path__ = [str(path)]
        sys.modules[name] = package
    load_module("attach.colors", SERVER / "attach" / "colors.py")
    load_module("attach.packs.base", SERVER / "attach" / "packs" / "base.py")
    return load_module(
        "attach.packs.fairy_eye", SERVER / "attach" / "packs" / "fairy_eye.py"
    )


PACK = load_pack()

import tkinter as tk  # noqa: E402  (after the pack loader sets up its package)

PALETTE = {
    "bg": "#181825", "surface": "#1e1e2e", "border": "#313244",
    "chip_bg": "#313244", "divider": "#313244", "text": "#cdd6f4",
    "dim": "#9399b2", "faint": "#6c7086", "accent": "#89b4fa",
    "error": "#f38ba8", "ok": "#a6e3a1",
}
BG_DARK = "#0b1020"
BG_LIGHT = "#dfe4ec"
FONT_PATH = r"C:\Windows\Fonts\msyh.ttc"
ORIGIN = (60, 60)


def font(size: int):
    if os.path.exists(FONT_PATH):
        return ImageFont.truetype(FONT_PATH, size)
    return ImageFont.load_default()


def make_window(size: int, bg: str):
    root = tk.Tk()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.geometry(f"{size}x{size}+{ORIGIN[0]}+{ORIGIN[1]}")
    canvas = tk.Canvas(root, width=size, height=size, bg=bg, highlightthickness=0)
    canvas.pack()
    root.update()
    return root, canvas


def grab(root, size: int):
    root.update()
    time.sleep(0.05)
    root.update()
    x, y = ORIGIN
    return ImageGrab.grab(bbox=(x, y, x + size, y + size))


def render(root, canvas, size: int, clock: float, **state):
    from attach.packs.base import PackContext

    canvas.delete("all")
    PACK.FairyEyePack().draw(PackContext(
        canvas=canvas, size=size, palette=PALETTE, theme="dark",
        phase=clock * 2.1667 % (2 * math.pi), busy=state.get("busy", False),
        hover=state.get("hover", 0.0), pressed=False,
        blinking=state.get("blinking", False), clock=clock,
        state_age=state.get("state_age", 999.0),
    ))
    return grab(root, size)


def fault_sample_times():
    """First clock value that shows each fault mode in the idle schedule."""
    found = {}
    for step in range(1400):
        clock = step * 0.01
        cycle_len = 4.6
        index = int(clock // cycle_len)
        in_cycle = clock - index * cycle_len
        start = 1.9 + PACK._rand(index * 3.7 + 1.0) * 1.7
        active = start <= in_cycle <= start + 0.42
        pulse = int((in_cycle - start) / 0.042) if active else 0
        mode = "blocks" if (index + pulse) % 2 else "threads"
        if active and mode not in found:
            found[mode] = clock + 0.02
        if len(found) == 2:
            break
    return found


def contact_sheet():
    faults = fault_sample_times()
    cards = (
        ("空闲 · 呼吸 / idle", 0.20, {}),
        ("空闲 · 脉冲环 / pulse", 0.62, {}),
        ("思考（预测中）/ thinking", 0.55, {"busy": True}),
        ("安抚（悬停）/ comforting", 0.90, {"hover": 1.0}),
        ("故障 · blocks", faults.get("blocks", 2.25), {}),
        ("故障 · threads", faults.get("threads", 2.35), {}),
        ("状态切换故障 / transition", 0.10, {"state_age": 0.05}),
        ("眨眼亮度闪烁 / blink", 0.20, {"blinking": True}),
    )
    size = 260
    root, canvas = make_window(size, BG_DARK)
    tiles = [(label, render(root, canvas, size, clock, **state))
             for label, clock, state in cards]
    root.destroy()

    cols, pad, label_h = 4, 18, 34
    sheet = Image.new(
        "RGB", (cols * size + (cols + 1) * pad, 2 * (size + label_h) + 3 * pad),
        "#10141f",
    )
    draw = ImageDraw.Draw(sheet)
    for index, (label, tile) in enumerate(tiles):
        row, col = divmod(index, cols)
        x = pad + col * (size + pad)
        y = pad + row * (size + label_h + pad)
        sheet.paste(tile, (x, y))
        draw.text((x + 6, y + size + 6), label, font=font(18), fill="#dbe4ff")
    sheet.save(OUT / "preview-states.png")


def sizes_sheet():
    """Every supported preset on a common 1:1 canvas, so sizes compare visually."""
    sizes = (32, 40, 56, 72, 96, 128, 160, 256)
    cell, pad, label_gap, columns = 300, 14, 24, 4
    root, canvas = make_window(256, BG_DARK)
    tiles = []
    for size in sizes:
        canvas.delete("all")
        root.geometry(f"{size}x{size}+{ORIGIN[0]}+{ORIGIN[1]}")
        canvas.configure(width=size, height=size)
        root.update()
        tiles.append((size, render(root, canvas, size, 0.42)))
    root.destroy()

    rows = [tiles[i:i + columns] for i in range(0, len(tiles), columns)]
    sheet = Image.new(
        "RGB",
        (columns * (cell + pad) + pad,
         len(rows) * (cell + label_gap + pad) + pad),
        "#10141f",
    )
    draw = ImageDraw.Draw(sheet)
    for row_index, row in enumerate(rows):
        for column, (size, tile) in enumerate(row):
            x = pad + column * (cell + pad)
            y = pad + row_index * (cell + label_gap + pad)
            # Actual pixels, centered: 32 px really looks small next to 256 px.
            sheet.paste(tile, (x + (cell - size) // 2, y + (cell - size) // 2))
            draw.text((x + 6, y + cell + 2), f"{size} px",
                      font=font(15), fill="#dbe4ff")
    sheet.save(OUT / "preview-sizes.png")


def light_preview():
    size = 200
    root, canvas = make_window(size, BG_LIGHT)
    render(root, canvas, size, 0.62).save(OUT / "preview-light.png")
    root.destroy()


def animated_gif():
    fps, size = 12.5, 220
    for name, total, busy in (
        ("preview-idle.gif", 4.0, False),
        ("preview-thinking.gif", 2.2, True),
    ):
        frames = []
        root, canvas = make_window(size, BG_DARK)
        for index in range(int(total * fps)):
            image = render(root, canvas, size, index / fps, busy=busy)
            frames.append(image.convert("P", palette=Image.ADAPTIVE))
        root.destroy()
        frames[0].save(
            OUT / name, save_all=True, append_images=frames[1:],
            duration=int(1000 / fps), loop=0,
        )


def motion_strip():
    """Five sampled frames from each GIF, side by side (lash/breath/lid motion)."""
    fps, samples = 12.5, (0.0, 0.8, 1.6, 2.4, 3.2)
    rows = []
    for name in ("preview-idle.gif", "preview-thinking.gif"):
        animation = Image.open(OUT / name)
        frames = []
        for moment in samples:
            animation.seek(int(moment * fps) % animation.n_frames)
            frames.append(animation.convert("RGB"))
        rows.append(frames)
    width, height = rows[0][0].size
    sheet = Image.new("RGB", (5 * width + 60, 2 * height + 50), "#10141f")
    for row, frames in enumerate(rows):
        for column, frame in enumerate(frames):
            sheet.paste(frame, (12 + column * (width + 10), 30 + row * (height + 20)))
    sheet.save(OUT / "preview-motion-strip.png")


if __name__ == "__main__":
    contact_sheet()
    sizes_sheet()
    light_preview()
    animated_gif()
    motion_strip()
    print("previews written to", OUT)
