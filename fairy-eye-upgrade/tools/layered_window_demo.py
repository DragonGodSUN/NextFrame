"""Minimal feasibility spike: draw the Fairy eye into a Win32 **layered window**
with real per-pixel alpha, instead of Tk's colour-key transparency.

Why this exists
---------------
The shipped `fairy-eye` pack paints with tkinter Canvas on a
``-transparentcolor`` window. That gives *binary* transparency (a pixel is either
fully visible or fully transparent) and this Tk build also ignores stipple, so
every soft effect (halo, pulse ring, flicker, glitch) is approximated with
pre-blended colours and dashed rings. The planned upgrade replaces that
renderer with Pillow-drawn RGBA frames pushed to the desktop through
``UpdateLayeredWindow``, which supports true alpha — the upstream SVG's radial
gradients and masked scanline halo then render faithfully.

This file is a **throw-away-but-runnable** demo, not production code. It proves
on this machine that:

* a ``WS_EX_LAYERED`` window can show a premultiplied ARGB surface with smooth
  alpha edges and translucent halos;
* a 30 fps redraw keeps CPU reasonable at icon sizes (see ``--fps``);
* the window can stay ``WS_EX_NOACTIVATE`` + ``WS_EX_TOPMOST`` + toolwindow, so
  it behaves like the current launcher (no focus stealing);
* a normal click closes it and Esc is polled (no keyboard focus needed).

Run it with the DSH-bundled Python (it ships Pillow; the app runtime does not
need Pillow — only this demo and the preview tooling do):

    "$env:USERPROFILE\\.dsh\\dsh-runtimes\\dsh-primary-runtime\\dependencies\\python\\python.exe" \
        fairy-eye-upgrade\\tools\\layered_window_demo.py --duration 6 --screenshot layered-demo.png

Options: ``--size`` (px, default 240), ``--duration`` (seconds), ``--fps``,
``--snapshot`` (RGBA PNG of one frame), ``--screenshot`` (desktop grab of the
window region, i.e. proof of the actual alpha compositing), ``--position``.

Windows only. Everything is ctypes + Pillow; no pywin32, no win32gui.
"""

from __future__ import annotations

import argparse
import ctypes
import sys
import time
from ctypes import wintypes

try:
    from PIL import Image, ImageChops, ImageDraw
except ImportError:  # pragma: no cover - demo tooling only
    sys.exit("Pillow is required for this demo (the DSH Python has it).")

if sys.platform != "win32":  # pragma: no cover
    sys.exit("This layered-window demo is Windows-only.")

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
try:  # 1 ms timer resolution so SetTimer(33) really means ~30 fps
    winmm = ctypes.WinDLL("winmm")
except OSError:  # pragma: no cover - always present on Windows
    winmm = None

# LPARAM/WPARAM are pointer-sized; without explicit prototypes ctypes would
# truncate them to C int and raise OverflowError inside the window procedure.
user32.DefWindowProcW.argtypes = [
    wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
]
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.PostQuitMessage.argtypes = [ctypes.c_int]
user32.PostQuitMessage.restype = None

# ── Win32 constants ────────────────────────────────────────────────────────
WS_POPUP = 0x80000000
WS_EX_LAYERED = 0x00080000
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
ULW_ALPHA = 0x00000002
AC_SRC_OVER = 0x00
AC_SRC_ALPHA = 0x01
WM_DESTROY = 0x0002
WM_TIMER = 0x0113
WM_LBUTTONUP = 0x0202
WM_PAINT = 0x000F
PM_REMOVE = 0x0001
SM_CXSCREEN, SM_CYSCREEN = 0, 1
VK_ESCAPE = 0x1B
DIB_RGB_COLORS = 0
BI_RGB = 0
SRCCOPY = 0x00CC0020

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(
    LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", ctypes.c_ubyte),
        ("BlendFlags", ctypes.c_ubyte),
        ("SourceConstantAlpha", ctypes.c_ubyte),
        ("AlphaFormat", ctypes.c_ubyte),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class RGBQUAD(ctypes.Structure):
    _fields_ = [
        ("rgbBlue", ctypes.c_ubyte),
        ("rgbGreen", ctypes.c_ubyte),
        ("rgbRed", ctypes.c_ubyte),
        ("rgbReserved", ctypes.c_ubyte),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", RGBQUAD * 1)]


# ── Artwork (Pillow, supersampled, normalised 160×160 stage) ───────────────
DISC_A, DISC_MID, DISC_B = "#4053f0", "#3045dc", "#3d50c8"
RIM, LASH, SCLERA = "#f2fbff", "#2b3388", "#eef0f5"
LAYER3, IRIS, PUPIL, WHITE = "#9daee0", "#317bcf", "#3b3d8a", "#f5f8fd"
HALO = "#c9f8ff"


def _premul_bytes(image: Image.Image) -> bytes:
    """RGBA → premultiplied BGRA bytes for UpdateLayeredWindow."""
    r, g, b, a = image.split()
    r = ImageChops.multiply(r, a)
    g = ImageChops.multiply(g, a)
    b = ImageChops.multiply(b, a)
    return Image.merge("RGBA", (b, g, r, a)).tobytes()


class FairyArt:
    """Renders one frame of a reference-shaped eye with true alpha."""

    def __init__(self, size: int, supersample: int = 3) -> None:
        self.size = size
        self.ss = supersample
        self.canvas_px = size * supersample

        # Coordinate helper: the upstream stage is 160×160.
        def px(value: float) -> float:
            return value / 160.0 * self.canvas_px

        self.px = px
        self.static = self._static_layers()
        self.lashes = self._lash_layer()

    # -- helpers ---------------------------------------------------------
    def _layer(self) -> Image.Image:
        return Image.new("RGBA", (self.canvas_px, self.canvas_px), (0, 0, 0, 0))

    def _disc(self) -> Image.Image:
        layer = self._layer()
        draw = ImageDraw.Draw(layer)
        r = self.px(68)
        # Vertical top-light gradient, clipped to the disc.
        gradient = Image.new("RGBA", (1, self.canvas_px))
        for y in range(self.canvas_px):
            t = y / max(1, self.canvas_px - 1)
            if t <= 0.54:
                colour = _mix(DISC_A, DISC_MID, t / 0.54)
            else:
                colour = _mix(DISC_MID, DISC_B, (t - 0.54) / 0.46)
            gradient.putpixel((0, y), colour)
        gradient = gradient.resize((self.canvas_px, self.canvas_px))
        mask = Image.new("L", (self.canvas_px, self.canvas_px), 0)
        ImageDraw.Draw(mask).ellipse(
            [self.px(80) - r, self.px(80) - r,
             self.px(80) + r, self.px(80) + r], fill=255,
        )
        layer.paste(gradient, (0, 0), mask)
        # Thin white rim.
        draw.ellipse(
            [self.px(80) - r, self.px(80) - r,
             self.px(80) + r, self.px(80) + r],
            outline=RIM, width=max(1, round(self.px(1.2))),
        )
        # Radial outer halo, with real alpha falloff (ring stack → smooth on
        # downscale; a plain radial gradient would be brightest off-centre).
        layer = Image.alpha_composite(layer, _ring_gradient(
            self.px(80), self.px(80), self.px(63.2), self.px(79), 0.405, 0.50,
            HALO, self.canvas_px, steps=20, width=max(1, self.ss),
        ))
        return layer

    def _lash_layer(self) -> Image.Image:
        layer = self._layer()
        draw = ImageDraw.Draw(layer)
        cx = cy = self.px(80)
        r = self.px(51.75)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=LASH)
        half = self.px(43)
        square = Image.new("RGBA", (self.canvas_px, self.canvas_px), (0, 0, 0, 0))
        ImageDraw.Draw(square).rounded_rectangle(
            [cx - half, cy - half, cx + half, cy + half],
            radius=self.px(2), fill=LASH,
        )
        return Image.alpha_composite(layer, square)

    def _static_layers(self) -> Image.Image:
        layer = self._layer()
        draw = ImageDraw.Draw(layer)
        eye_scale = 0.9

        def eye_r(value: float) -> float:
            return self.px(80) - self.px(value * eye_scale)

        cx = cy = self.px(80)

        # Sclera + its radial halo (ring stack, same profile as the SVG stops).
        layer = Image.alpha_composite(layer, _ring_gradient(
            cx, cy, self.px(45.9 * eye_scale), self.px(56 * eye_scale), 0.208,
            0.50, "#ffffff", self.canvas_px, steps=16, width=max(1, self.ss),
        ))
        draw = ImageDraw.Draw(layer)
        r = self.px(48 * eye_scale)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=SCLERA)

        # Concentric eyeball layers.
        for radius, colour in (
            (33, LAYER3), (24.15, SCLERA), (23.5, IRIS), (16, PUPIL),
        ):
            rr = self.px(radius * eye_scale)
            draw.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=colour)

        # Lower-right highlight + halo.
        hx = cx + self.px((98 - 80) * eye_scale)
        hy = cy + self.px((100.5 - 80) * eye_scale)
        layer = Image.alpha_composite(layer, _ring_gradient(
            hx, hy, self.px(9.54 * eye_scale), self.px(18 * eye_scale), 0.173,
            0.55, WHITE, self.canvas_px, steps=14, width=max(1, self.ss),
        ))
        draw = ImageDraw.Draw(layer)
        rr = self.px(11 * eye_scale)
        draw.ellipse([hx - rr, hy - rr, hx + rr, hy + rr], fill=WHITE)

        # Scanlines across the disc (clip to the disc).
        disc = Image.new("L", (self.canvas_px, self.canvas_px), 0)
        ImageDraw.Draw(disc).ellipse(
            [cx - self.px(67), cy - self.px(67),
             cx + self.px(67), cy + self.px(67)], fill=255,
        )
        lines = Image.new("RGBA", (self.canvas_px, self.canvas_px), (0, 0, 0, 0))
        line_draw = ImageDraw.Draw(lines)
        step = max(1, round(self.px(4)))
        for y in range(0, self.canvas_px, step):
            line_draw.line(
                [(0, y), (self.canvas_px, y)],
                fill=(201, 248, 255, 6),
                width=max(1, round(self.px(1))),
            )
        lines.putalpha(ImageChops.multiply(lines.getchannel("A"), disc))
        layer = Image.alpha_composite(layer, lines)
        return layer

    # -- frame -----------------------------------------------------------
    def frame(self, angle_deg: float) -> Image.Image:
        cashed = self._disc_cache
        rotated = self.lashes.rotate(
            angle_deg, resample=Image.BICUBIC, center=(self.canvas_px / 2, self.canvas_px / 2)
        )
        frame = Image.alpha_composite(cashed, rotated)
        frame = Image.alpha_composite(frame, self.static)
        return frame.resize((self.size, self.size), Image.LANCZOS)

    @property
    def _disc_cache(self) -> Image.Image:
        cache = getattr(self, "__disc", None)
        if cache is None:
            cache = self._disc()
            setattr(self, "__disc", cache)
        return cache


def _hex_rgba(colour: str, alpha: float) -> tuple[int, int, int, int]:
    return (
        int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16),
        max(0, min(255, round(255 * alpha))),
    )


def _ring_gradient(cx: float, cy: float, r_inner: float, r_outer: float,
                   peak_frac: float, peak_alpha: float, colour: str,
                   canvas_px: int, *, steps: int = 20, width: int = 1) -> Image.Image:
    """A soft ring with alpha that rises to ``peak_frac`` then fades out.

    The SVG uses a radial-gradient fill; at 3× supersampling a stack of thin
    outline rings downsamples to the same smooth ramp without needing any
    per-pixel gradient math or numpy.
    """
    layer = Image.new("RGBA", (canvas_px, canvas_px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    for index in range(steps + 1):
        u = index / steps
        radius = r_inner + (r_outer - r_inner) * u
        if u <= peak_frac:
            alpha = peak_alpha * (u / peak_frac if peak_frac else 1.0)
        else:
            alpha = peak_alpha * ((1.0 - u) / (1.0 - peak_frac))
        if alpha <= 0.004:
            continue
        draw.ellipse(
            [cx - radius, cy - radius, cx + radius, cy + radius],
            outline=_hex_rgba(colour, alpha), width=width,
        )
    return layer


def _mix(from_hex: str, to_hex: str, t: float) -> tuple[int, int, int, int]:
    t = 0.0 if t < 0.0 else 1.0 if t > 1.0 else t
    a = tuple(int(from_hex[i:i + 2], 16) for i in (1, 3, 5))
    b = tuple(int(to_hex[i:i + 2], 16) for i in (1, 3, 5))
    return (
        round(a[0] + (b[0] - a[0]) * t),
        round(a[1] + (b[1] - a[1]) * t),
        round(a[2] + (b[2] - a[2]) * t),
        255,
    )


# ── Window plumbing ────────────────────────────────────────────────────────
class LayeredWindow:
    def __init__(self, art: FairyArt, fps: int = 30, position: tuple[int, int] | None = None) -> None:
        self.art = art
        self.size = art.size
        self.fps = fps
        self.epoch = time.perf_counter()
        self.screenshot_at = 1.2
        self.screenshot_path: str | None = None
        self.snapshot_path: str | None = None
        self._show_at = 0.0
        self._shown = False
        self.frame_times: list[float] = []

        user32.SetProcessDPIAware()
        self.hinstance = kernel32.GetModuleHandleW(None)
        self.class_name = f"NextFrameFairyLayeredDemo_{id(self)}"
        self._wndproc = WNDPROC(self._on_message)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = self.hinstance
        wc.lpszClassName = self.class_name
        wc.hCursor = user32.LoadCursorW(None, 32512)  # IDC_ARROW
        if not user32.RegisterClassW(ctypes.byref(wc)):
            raise ctypes.WinError(ctypes.get_last_error())

        ex_style = WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        screen_w = user32.GetSystemMetrics(SM_CXSCREEN)
        screen_h = user32.GetSystemMetrics(SM_CYSCREEN)
        x, y = position or ((screen_w - self.size) // 2, (screen_h - self.size) // 2)
        self.rect = (x, y, self.size, self.size)
        self.hwnd = user32.CreateWindowExW(
            ex_style, self.class_name, "Fairy layered demo",
            WS_POPUP, x, y, self.size, self.size,
            None, None, self.hinstance, None,
        )
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())

        self.screen_dc = user32.GetDC(None)
        self.mem_dc = gdi32.CreateCompatibleDC(self.screen_dc)

        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = self.size
        bmi.bmiHeader.biHeight = -self.size  # top-down
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB
        self.bits = ctypes.c_void_p()
        self.dib = gdi32.CreateDIBSection(
            self.mem_dc, ctypes.byref(bmi), DIB_RGB_COLORS,
            ctypes.byref(self.bits), None, 0,
        )
        if not self.dib:
            raise ctypes.WinError(ctypes.get_last_error())
        gdi32.SelectObject(self.mem_dc, self.dib)

    # -- painting --------------------------------------------------------
    def _push(self) -> None:
        started = time.perf_counter()
        frame = self.art.frame(self._angle())
        if self.snapshot_path and not getattr(self, "_snap_saved", False):
            frame.save(self.snapshot_path)
            self._snap_saved = True
        if self.screenshot_path and not getattr(self, "_shot_saved", False):
            if time.perf_counter() - self.epoch >= self.screenshot_at:
                self._grab()
                self._shot_saved = True

        data = _premul_bytes(frame)
        ctypes.memmove(self.bits, data, len(data))
        size = wintypes.SIZE(self.size, self.size)
        src = wintypes.POINT(0, 0)
        dst = wintypes.POINT(self.rect[0], self.rect[1])
        blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
        if not user32.UpdateLayeredWindow(
            self.hwnd, self.screen_dc, ctypes.byref(dst), ctypes.byref(size),
            self.mem_dc, ctypes.byref(src), 0, ctypes.byref(blend), ULW_ALPHA,
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        self.frame_times.append((time.perf_counter() - started) * 1000.0)

    def _angle(self) -> float:
        elapsed = max(0.0, time.perf_counter() - self.epoch)
        return (elapsed / 15.0) * 360.0  # 15 s per rotation, like the reference

    def _grab(self) -> None:
        try:
            from PIL import ImageGrab

            x, y, width, height = self.rect
            ImageGrab.grab(bbox=(x, y, x + width, y + height)).save(self.screenshot_path)
            print(f"screenshot saved: {self.screenshot_path}", flush=True)
        except Exception as exc:  # noqa: BLE001 — proof only
            print(f"screenshot failed: {exc}", flush=True)

    # -- message loop ----------------------------------------------------
    def _on_message(self, hwnd, msg, wparam, lparam):
        if msg == WM_TIMER:
            if user32.GetAsyncKeyState(VK_ESCAPE) & 0x8000:
                user32.DestroyWindow(hwnd)
                return 0
            self._push()
            return 0
        if msg == WM_LBUTTONUP:
            user32.DestroyWindow(hwnd)
            return 0
        if msg == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        if msg == WM_PAINT:
            return 0  # layered windows paint through UpdateLayeredWindow only
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def run(self, duration: float) -> None:
        self._push()
        user32.ShowWindow(self.hwnd, 5)  # SW_SHOW
        user32.SetTimer(self.hwnd, 1, max(10, int(1000 / self.fps)), None)
        if winmm:
            winmm.timeBeginPeriod(1)
        started = time.perf_counter()
        deadline = started + duration
        msg = wintypes.MSG()

        def close() -> None:
            user32.KillTimer(self.hwnd, 1)
            user32.DestroyWindow(self.hwnd)

        try:
            while True:
                # A slow frame (large icon) can keep WM_TIMER permanently
                # pending, so the deadline must be checked inside the drain
                # loop too, not only when the queue is empty.
                if time.perf_counter() >= deadline:
                    close()
                while user32.PeekMessageW(
                    ctypes.byref(msg), None, 0, 0, PM_REMOVE
                ):
                    if msg.message == 0x0012:  # WM_QUIT
                        return
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))
                    if time.perf_counter() >= deadline:
                        close()
                time.sleep(0.002)
        finally:
            self._cleanup()
            if winmm:
                winmm.timeEndPeriod(1)

    def _cleanup(self) -> None:
        user32.KillTimer(self.hwnd, 1)
        if self.dib:
            gdi32.DeleteObject(self.dib)
            self.dib = None
        if self.mem_dc:
            gdi32.DeleteDC(self.mem_dc)
            self.mem_dc = None
        if self.screen_dc:
            user32.ReleaseDC(None, self.screen_dc)
            self.screen_dc = None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", type=int, default=240, help="window diameter in px")
    parser.add_argument("--supersample", type=int, default=3,
                        help="render at N× then downscale (2 is ~40%% cheaper)")
    parser.add_argument("--duration", type=float, default=6.0, help="seconds on screen")
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--snapshot", help="save one RGBA frame as PNG")
    parser.add_argument("--screenshot", help="save a desktop grab of the window")
    parser.add_argument("--x", type=int, default=None)
    parser.add_argument("--y", type=int, default=None)
    args = parser.parse_args(argv)

    art = FairyArt(max(64, min(512, args.size)), supersample=max(1, min(4, args.supersample)))
    window = LayeredWindow(art, fps=max(6, min(120, args.fps)),
                           position=(args.x, args.y) if args.x is not None and args.y is not None else None)
    window.snapshot_path = args.snapshot
    window.screenshot_path = args.screenshot
    print(
        f"layered window shown: {args.size}px at {window.rect}, {args.fps}fps, "
        f"{args.duration}s (click or Esc to close)",
        flush=True,
    )
    started = time.perf_counter()
    window.run(args.duration)
    elapsed = time.perf_counter() - started
    times = sorted(window.frame_times)
    if times:
        average = sum(times) / len(times)
        p95 = times[min(len(times) - 1, int(len(times) * 0.95))]
        width = max(1, len(times))
        print(
            f"frame time: avg {average:.1f} ms, p95 {p95:.1f} ms, "
            f"{width / elapsed:.1f} fps over {len(times)} frames"
        )
    print(f"closed after {elapsed:.2f}s; alpha surface OK", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
