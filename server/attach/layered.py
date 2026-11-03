"""Win32 layered window for the launcher icon — true per-pixel alpha (M2).

The Tk colour-key window only does binary transparency, which is why the
fairy-eye pack approximates every soft effect. This module owns the *visual*
half of the A1 hybrid: a ``WS_EX_LAYERED`` popup that receives premultiplied
RGBA frames via ``UpdateLayeredWindow`` and nothing else.

Interaction stays with the existing Tk window (A1 混合):

* this window is ``WS_EX_TRANSPARENT`` — the mouse falls through it to the
  Tk window underneath, which keeps painting an opaque disc silhouette as
  the hit area (click / drag / wheel / right-click menu / tooltip unchanged);
* it is made *owned* by the Tk window (``GWL_HWNDPARENT``), so Windows keeps
  it above its owner and ties its lifetime to the overlay thread;
* the ball's ticker pushes frames; this class never pumps messages of its
  own — the Tk mainloop already dispatches messages for every window the
  thread created (``WM_PAINT`` is a no-op for layered windows).

Everything here is ctypes; no pywin32. Any failure raises ``OSError`` and the
caller latches back to the pure-Tk renderer — the icon keeps working with the
0.3.7 look (see ``_Ball`` in ``overlay.py``).

Geometry: the visual window is *larger* than the Tk hit window — ``pad`` stage
units (of the 160-unit stage) per side become transparent margin where the
halo field and the expanding pulse ring live. The renderer draws the same
stage; the ball only has to keep both windows centred on each other.
"""

from __future__ import annotations

import ctypes
import logging
import math

from .render import pillow_available

logger = logging.getLogger(__name__)

if pillow_available():  # the RGBA path is meaningless without Pillow
    from PIL import Image, ImageChops
else:  # pragma: no cover - non-Windows / stripped venv keeps importing
    Image = None
    ImageChops = None

STAGE = 160.0

# ── Win32 constants (subset of the layered-window demo) ────────────────────
_WS_POPUP = 0x80000000
_WS_EX_LAYERED = 0x00080000
_WS_EX_TRANSPARENT = 0x00000020
_WS_EX_TOPMOST = 0x00000008
_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_NOACTIVATE = 0x08000000
_ULW_ALPHA = 0x00000002
_AC_SRC_OVER = 0x00
_AC_SRC_ALPHA = 0x01
_HWNDPARENT = -8  # GWL_HWNDPARENT
_HTTRANSPARENT = -1
_WM_NCHITTEST = 0x0084
_WM_PAINT = 0x000F


def layered_windows_supported() -> bool:
    """True when the RGBA + layered-window path can work on this machine."""
    import sys

    return sys.platform == "win32" and pillow_available()


def premultiply_rgba(image):
    """Straight-alpha RGBA → premultiplied BGRA bytes (UpdateLayeredWindow)."""
    r, g, b, a = image.split()
    r = ImageChops.multiply(r, a)
    g = ImageChops.multiply(g, a)
    b = ImageChops.multiply(b, a)
    return Image.merge("RGBA", (b, g, r, a)).tobytes()


def layered_size(ball_size: int, pad: float) -> int:
    """Visual window diameter for a ball of ``ball_size`` px (stage 160+2·pad)."""
    return max(8, int(math.ceil(ball_size * (STAGE + 2.0 * pad) / STAGE)))


def margin_px(ball_size: int, pad: float) -> int:
    """How far the visual window extends beyond the hit window, per side."""
    return (layered_size(ball_size, pad) - ball_size) // 2


class LayeredBallWindow:
    """One click-through RGBA window; frames arrive via :meth:`push`."""

    def __init__(self, owner_hwnd: int, size: int, pad: float = 40.0) -> None:
        if not layered_windows_supported():
            raise OSError("layered windows need Windows + Pillow")
        import ctypes
        from ctypes import wintypes

        self._ct = ctypes
        self.size = int(size)
        self.pad = float(pad)
        self._visible = False
        self._position = (0, 0)

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._user32 = user32
        self._gdi32 = gdi32

        # LPARAM/WPARAM are pointer-sized; without prototypes ctypes would
        # truncate them and raise inside the window procedure.
        user32.DefWindowProcW.argtypes = [
            wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
        ]
        user32.DefWindowProcW.restype = ctypes.c_ssize_t
        LRESULT = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(
            LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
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

        self._wndproc = WNDPROC(self._on_message)
        self._class_name = f"NextFrameBallLayered_{id(self):x}"
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = kernel32.GetModuleHandleW(None)
        wc.lpszClassName = self._class_name
        wc.hCursor = user32.LoadCursorW(None, 32512)  # IDC_ARROW
        # 64-bit handles overflow ctypes' default c_int conversion — every
        # function taking or returning a handle needs explicit argtypes.
        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE
        user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
        user32.RegisterClassW.restype = wintypes.ATOM
        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
        ]
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.DestroyWindow.argtypes = [wintypes.HWND]
        user32.DestroyWindow.restype = wintypes.BOOL
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.ShowWindow.restype = wintypes.BOOL
        user32.SetWindowPos.argtypes = [
            wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL
        user32.UpdateLayeredWindow.argtypes = [
            wintypes.HWND, wintypes.HDC, ctypes.POINTER(wintypes.POINT),
            ctypes.POINTER(wintypes.SIZE), wintypes.HDC,
            ctypes.POINTER(wintypes.POINT), wintypes.COLORREF,
            ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD,
        ]
        user32.UpdateLayeredWindow.restype = wintypes.BOOL
        user32.GetDC.argtypes = [wintypes.HWND]
        user32.GetDC.restype = wintypes.HDC
        user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
        user32.ReleaseDC.restype = ctypes.c_int
        gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
        gdi32.CreateCompatibleDC.restype = wintypes.HDC
        gdi32.CreateDIBSection.argtypes = [
            wintypes.HDC, ctypes.POINTER(BITMAPINFO), wintypes.UINT,
            ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD,
        ]
        gdi32.CreateDIBSection.restype = wintypes.HBITMAP
        gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
        gdi32.SelectObject.restype = wintypes.HGDIOBJ
        gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        gdi32.DeleteObject.restype = wintypes.BOOL
        gdi32.DeleteDC.argtypes = [wintypes.HDC]
        gdi32.DeleteDC.restype = wintypes.BOOL
        if not user32.RegisterClassW(ctypes.byref(wc)):
            raise OSError(f"RegisterClassW failed: {ctypes.get_last_error()}")

        ex_style = (
            _WS_EX_LAYERED | _WS_EX_TRANSPARENT | _WS_EX_TOPMOST
            | _WS_EX_TOOLWINDOW | _WS_EX_NOACTIVATE
        )
        self._hwnd = user32.CreateWindowExW(
            ex_style, self._class_name, "NextFrame ball",
            _WS_POPUP, 0, 0, self.size, self.size,
            None, None, wc.hInstance, None,
        )
        if not self._hwnd:
            raise OSError(f"CreateWindowExW failed: {ctypes.get_last_error()}")

        # Owned by the Tk hit window: stays above it, dies with the thread.
        # (64-bit user32 exports SetWindowLongPtrW; 32-bit builds only have W.)
        set_owner = getattr(user32, "SetWindowLongPtrW", None) or user32.SetWindowLongW
        set_owner.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        set_owner.restype = ctypes.c_ssize_t
        set_owner(self._hwnd, _HWNDPARENT, owner_hwnd)

        self._screen_dc = user32.GetDC(None)
        self._mem_dc = gdi32.CreateCompatibleDC(self._screen_dc)
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = self.size
        bmi.bmiHeader.biHeight = -self.size  # top-down
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0  # BI_RGB
        self._bits = ctypes.c_void_p()
        self._dib = gdi32.CreateDIBSection(
            self._mem_dc, ctypes.byref(bmi), 0,  # DIB_RGB_COLORS
            ctypes.byref(self._bits), None, 0,
        )
        if not self._dib or not self._bits:
            raise OSError(f"CreateDIBSection failed: {ctypes.get_last_error()}")
        gdi32.SelectObject(self._mem_dc, self._dib)
        self._blend = BLENDFUNCTION(_AC_SRC_OVER, 0, 255, _AC_SRC_ALPHA)

    # ── window procedure (message pump = the Tk mainloop) ─────────────────
    def _on_message(self, hwnd, msg, wparam, lparam):
        if msg == _WM_NCHITTEST:
            return _HTTRANSPARENT  # belt & braces beside WS_EX_TRANSPARENT
        if msg == _WM_PAINT:
            return 0  # layered windows paint through UpdateLayeredWindow only
        return self._user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    # ── frame / geometry ─────────────────────────────────────────────────
    def push(self, image, x: int, y: int) -> None:
        """Composite one straight-alpha frame at top-left ``x, y`` (screen)."""
        from ctypes import wintypes

        if image.size != (self.size, self.size):
            image = image.resize((self.size, self.size), Image.LANCZOS)
        data = premultiply_rgba(image)
        self._ct.memmove(self._bits, data, len(data))
        sz = wintypes.SIZE(self.size, self.size)
        src = wintypes.POINT(0, 0)
        dst = wintypes.POINT(int(x), int(y))
        self._position = (int(x), int(y))
        if not self._user32.UpdateLayeredWindow(
            self._hwnd, self._screen_dc, ctypes.byref(dst), ctypes.byref(sz),
            self._mem_dc, ctypes.byref(src), 0, ctypes.byref(self._blend),
            _ULW_ALPHA,
        ):
            raise OSError(
                f"UpdateLayeredWindow failed: {self._ct.get_last_error()}"
            )

    def move(self, x: int, y: int) -> None:
        """Reposition without pushing a new frame (drag / clamp)."""
        if (int(x), int(y)) == self._position:
            return
        self._position = (int(x), int(y))
        # SWP_NOSIZE|SWP_NOACTIVATE|SWP_NOOWNERZORDER: geometry only.
        self._user32.SetWindowPos(
            self._hwnd, 0, int(x), int(y), 0, 0, 0x0001 | 0x0010 | 0x0200,
        )

    def show(self) -> None:
        if not self._visible:
            self._user32.ShowWindow(self._hwnd, 8)  # SW_SHOWNA — never activate
            self._visible = True

    def hide(self) -> None:
        if self._visible:
            self._user32.ShowWindow(self._hwnd, 0)  # SW_HIDE
            self._visible = False

    def close(self) -> None:
        """Destroy the window and free the DIB (idempotent)."""
        try:
            if self._hwnd:
                self._user32.DestroyWindow(self._hwnd)
        except Exception:  # noqa: BLE001 — teardown best effort
            pass
        self._hwnd = None
        try:
            if self._dib:
                self._gdi32.DeleteObject(self._dib)
            if self._mem_dc:
                self._gdi32.DeleteDC(self._mem_dc)
            if self._screen_dc:
                self._user32.ReleaseDC(None, self._screen_dc)
        except Exception:  # noqa: BLE001
            pass
        self._dib = self._mem_dc = self._screen_dc = None

    def __del__(self):  # pragma: no cover - best effort
        try:
            self.close()
        except Exception:
            pass


__all__ = [
    "LayeredBallWindow",
    "layered_size",
    "layered_windows_supported",
    "margin_px",
    "premultiply_rgba",
]
