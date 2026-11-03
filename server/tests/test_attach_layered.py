"""Tests for the M2 renderer plumbing: layered-window helpers, the RGBA
mode resolution in ``_Ball`` and the ``attach_ball_renderer`` config chain.

The real Win32 window is never created here — everything window-shaped is
monkeypatched, so the suite also runs on machines where the layered path
cannot exist (the code must fall back, not crash).
"""

import pytest

from attach import overlay as overlay_module
from attach.layered import (
    layered_size,
    layered_windows_supported,
    margin_px,
    premultiply_rgba,
)
from models.config import ConfigData
from attach.overlay import _Ball, _normalize_renderer
from attach.render import get_rgba_renderer


# ── pure helpers ────────────────────────────────────────────────────────────

def test_layered_size_and_margin():
    # pad=40 stage units → the visual window is 240/160 = 1.5× the ball.
    assert layered_size(96, 40.0) == 144
    assert margin_px(96, 40.0) == 24
    assert layered_size(72, 0.0) == 72
    assert margin_px(72, 0.0) == 0
    # Tiny balls never produce degenerate windows.
    assert layered_size(8, 40.0) >= 8


def test_premultiply_rgba():
    from PIL import Image

    image = Image.new("RGBA", (2, 1))
    image.putpixel((0, 0), (200, 100, 50, 128))   # half transparent
    image.putpixel((1, 0), (10, 20, 30, 255))     # opaque
    data = premultiply_rgba(image)
    # UpdateLayeredWindow wants premultiplied BGRA, top-down rows.
    assert data[0:4] == bytes((25, 50, 100, 128))     # c·a/255 per channel
    assert data[4:8] == bytes((30, 20, 10, 255))


def test_normalize_renderer():
    assert _normalize_renderer("auto") == "auto"
    assert _normalize_renderer("tk") == "tk"
    assert _normalize_renderer("TK") == "tk"
    assert _normalize_renderer("hardware") == "auto"
    assert _normalize_renderer(None) == "auto"
    assert _normalize_renderer("") == "auto"


def test_pillow_backend_registry():
    """fairy-eye ships an RGBA backend; the Tk-only packs resolve to None."""
    if not layered_windows_supported():
        pytest.skip("needs Windows + Pillow")
    assert get_rgba_renderer("fairy-eye") is not None
    for pack_id in ("geo-fish", "orbit", "fairy"):
        assert get_rgba_renderer(pack_id) is None


# ── _Ball mode resolution (no Tk — instance built via __new__) ──────────────

class _FakePack:
    def __init__(self, pack_id: str) -> None:
        self.id = pack_id
        self.label = pack_id
        self.label_en = pack_id
        self.hit_radius = 0.5


def _bare_ball(mode: str = "auto", failed: bool = False) -> _Ball:
    """A _Ball shell with only the attributes the renderer logic touches."""
    ball = _Ball.__new__(_Ball)
    ball._renderer_mode = mode
    ball._layered_failed = failed
    ball._layered = None
    ball._rgba = None
    ball._layered_key = None
    ball._glow = 1.0
    ball._size = 96
    ball._pos = (10, 10)
    ball._hit_painted = False
    return ball


@pytest.mark.parametrize(
    ("mode", "supported", "backend", "failed", "expected"),
    [
        ("auto", True, True, False, True),    # the happy RGBA path
        ("tk", True, True, False, False),     # forced legacy renderer
        ("auto", False, True, False, False),  # non-Windows / no Pillow
        ("auto", True, False, False, False),  # Tk-only pack (geo-fish…)
        ("auto", True, True, True, False),    # an earlier failure latched
    ],
)
def test_use_rgba_matrix(monkeypatch, mode, supported, backend, failed, expected):
    monkeypatch.setattr(overlay_module, "layered_windows_supported", lambda: supported)
    monkeypatch.setattr(
        overlay_module, "get_rgba_renderer",
        lambda pack_id: object() if backend else None,
    )
    ball = _bare_ball(mode=mode, failed=failed)
    assert ball._use_rgba(_FakePack("fairy-eye")) is expected


def test_ensure_layered_failure_latches(monkeypatch):
    """A broken layered window falls back instead of retrying every frame."""
    calls = []

    def _boom(*args, **kwargs):
        calls.append(1)
        raise OSError("no layered windows for you")

    monkeypatch.setattr(overlay_module, "layered_windows_supported", lambda: True)
    monkeypatch.setattr(overlay_module, "get_rgba_renderer", lambda pack_id: object())
    monkeypatch.setattr(overlay_module, "LayeredBallWindow", _boom)

    ball = _bare_ball()
    pack = _FakePack("fairy-eye")
    assert ball._ensure_layered(pack) is False
    assert ball._layered_failed is True
    assert ball._layered is None and ball._rgba is None
    # Once latched, _use_rgba is False: the ticker stops asking entirely.
    assert ball._use_rgba(pack) is False


def test_ensure_layered_success(monkeypatch):
    created = {}

    class _FakeWindow:
        def __init__(self, owner, size, pad=0.0) -> None:
            created["size"] = size
            created["pad"] = pad
            created["owner"] = owner

        def move(self, x, y) -> None:
            created["pos"] = (x, y)

        def close(self) -> None:
            created["closed"] = True

    class _FakeRenderer:
        def __init__(self, size, supersample=2, pad=0.0, glow=1.0) -> None:
            created["render_size"] = size
            created["render_pad"] = pad
            created["render_glow"] = glow

    monkeypatch.setattr(overlay_module, "layered_windows_supported", lambda: True)
    monkeypatch.setattr(overlay_module, "get_rgba_renderer", lambda pack_id: _FakeRenderer)
    monkeypatch.setattr(overlay_module, "LayeredBallWindow", _FakeWindow)

    ball = _bare_ball()
    ball.win = type("W", (), {"winfo_id": lambda self: 4321})()
    assert ball._ensure_layered(_FakePack("fairy-eye")) is True
    # Visual window = 96·(160+80)/160 = 144 px; the renderer draws that same
    # stage (same px-per-unit as the Tk path, transparent margin around it).
    assert created["size"] == 144
    assert created["render_size"] == 144
    assert created["render_pad"] == overlay_module._BALL_PAD
    assert created["pos"] == (10 - 24, 10 - 24)
    assert created["render_glow"] == 1.0
    assert ball._layered_key == ("fairy-eye", 96, 1.0)

    # A size change invalidates the pair and closes the old window.
    created.clear()
    ball._size = 128
    assert ball._ensure_layered(_FakePack("fairy-eye")) is True
    assert created.get("closed") is True
    assert created["size"] == layered_size(128, overlay_module._BALL_PAD)


def test_render_bridge_maps_pack_context():
    """FairyEyePack.render_rgba forwards the PackContext fields verbatim."""
    from attach.packs import PackContext
    from attach.packs.fairy_eye import FairyEyePack

    recorded = {}

    class _FakeRenderer:
        def render(self, **kwargs) -> str:
            recorded.update(kwargs)
            return "frame"

    ctx = PackContext(
        canvas=None, size=96, palette={}, theme="dark", phase=1.0,
        busy=True, hover=0.5, pressed=False, blinking=True, clock=12.5,
        state_age=0.1, intensity=1.4, glitch=False,
    )
    assert FairyEyePack().render_rgba(ctx, _FakeRenderer()) == "frame"
    assert recorded == {
        "clock": 12.5, "busy": True, "hover": 0.5, "pressed": False,
        "blinking": True, "intensity": 1.4, "glitch": False,
        "state_age": 0.1,
    }


# ── config chain ────────────────────────────────────────────────────────────

def test_config_defaults_to_auto():
    assert ConfigData().attach_ball_renderer == "auto"


def test_renderer_field_persists():
    from services.config_service import NON_LLM_FIELDS

    assert "attach_ball_renderer" in NON_LLM_FIELDS


def test_apply_size_marks_hit_shape_stale(monkeypatch):
    """Enlarging the icon must repaint the input layer's hit disc.

    Regression (user feedback 0.3.8): Tk canvases keep their items through a
    resize, so the navy hit disc stayed at the old diameter and poked out of
    the enlarged artwork's transparent margin.
    """
    ball = _Ball.__new__(_Ball)
    ball._size = 72
    ball._hit_painted = True
    ball._tip = None
    configured = {}

    class _Canvas:
        def configure(self, **kwargs) -> None:
            configured.update(kwargs)

    ball.canvas = _Canvas()
    monkeypatch.setattr(overlay_module._Ball, "_place_clamped", lambda self: None)
    monkeypatch.setattr(overlay_module._Ball, "_draw", lambda self: None)

    ball._apply_size(96)
    assert ball._size == 96
    assert configured == {"width": 96, "height": 96}
    assert ball._hit_painted is False   # _draw will repaint the silhouette

    # Same size again → no-op, the flag stays untouched either way.
    ball._hit_painted = True
    ball._apply_size(96)
    assert ball._hit_painted is True


def test_glow_reaches_the_renderer_and_cache_key(monkeypatch):
    """attach_ball_glow is baked into the renderer and rebuilds the pair."""
    created = {}

    class _FakeWindow:
        def __init__(self, owner, size, pad=0.0) -> None:
            created["size"] = size

        def move(self, x, y) -> None:
            pass

        def close(self) -> None:
            pass

    class _FakeRenderer:
        def __init__(self, size, supersample=2, pad=0.0, glow=1.0) -> None:
            created.setdefault("glow", []).append(glow)

    monkeypatch.setattr(overlay_module, "layered_windows_supported", lambda: True)
    monkeypatch.setattr(overlay_module, "get_rgba_renderer", lambda pack_id: _FakeRenderer)
    monkeypatch.setattr(overlay_module, "LayeredBallWindow", _FakeWindow)

    ball = _bare_ball()
    ball.win = type("W", (), {"winfo_id": lambda self: 1})()
    ball._glow = 1.4
    assert ball._ensure_layered(_FakePack("fairy-eye")) is True
    assert created["glow"] == [1.4]
    assert ball._layered_key == ("fairy-eye", 96, 1.4)

    # A glow change invalidates the cache: the renderer is rebuilt once.
    ball._glow = 0.0
    assert ball._ensure_layered(_FakePack("fairy-eye")) is True
    assert created["glow"] == [1.4, 0.0]
    assert ball._layered_key == ("fairy-eye", 96, 0.0)


def test_glow_config_bounds():
    from pydantic import ValidationError

    assert ConfigData().attach_ball_glow == 1.0
    assert ConfigData(attach_ball_glow=0.0).attach_ball_glow == 0.0
    assert ConfigData(attach_ball_glow=2.0).attach_ball_glow == 2.0
    for bad in (-0.1, 2.1):
        with pytest.raises(ValidationError):
            ConfigData(attach_ball_glow=bad)
