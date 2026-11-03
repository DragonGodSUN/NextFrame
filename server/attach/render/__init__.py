"""Optional Pillow-backed RGBA renderers for the launcher packs.

The Tk colour-key window cannot show real translucency, so packs that want
soft halos / true alpha ship a second rendering backend here. Each backend
draws the same artwork the Tk pack draws, but into a Pillow RGBA image that
the overlay pushes through a Win32 layered window (Windows only).

``get_rgba_renderer`` is the single lookup the overlay uses: it returns the
renderer *class* for a pack id, or ``None`` when Pillow is missing (other
platforms) or the pack has no RGBA backend yet — both cases fall back to the
existing Tk painting without any caller-side special-casing.
"""

from __future__ import annotations


def pillow_available() -> bool:
    """True when Pillow can be imported (runtime dependency on Windows)."""
    try:
        import PIL  # noqa: F401
    except ImportError:  # pragma: no cover - non-Windows / stripped venv
        return False
    return True


def get_rgba_renderer(pack_id: str):
    """Renderer class for ``pack_id``, or ``None`` to keep the Tk path.

    The returned class is callable as ``cls(size, supersample=2)`` and its
    instances expose ``render(**state) -> PIL.Image`` (straight alpha).
    """
    if not pillow_available():  # pragma: no cover - depends on venv
        return None
    if pack_id == "fairy-eye":
        from .fairy_eye_rgba import FairyEyeRenderer

        return FairyEyeRenderer
    return None  # geo-fish / orbit / fairy still paint on Tk


__all__ = ["get_rgba_renderer", "pillow_available"]
