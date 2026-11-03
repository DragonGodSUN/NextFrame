"""The standardized animation-pack interface for the floating launcher.

A pack is a **stateless painter**: the overlay owns the ticker, the size, the
theme, hover/press state and the blink timer, and calls ``draw(ctx)`` once per
frame on a clean canvas. Everything a pack needs is in :class:`PackContext`;
everything it may use lives in this module (geometry + palette helpers).

Adding a pack
-------------
1. Create ``server/attach/packs/<name>.py`` with a class that defines
   ``id`` / ``label`` / ``label_en`` and ``draw(ctx)``.
2. Register an instance in ``server/attach/packs/__init__.py``.
3. That is all: the right-click menu, the web quick panel (``/api/attach/packs``)
   and the settings picker discover it automatically.

Optional RGBA backend
---------------------
A pack *may* also define ``render_rgba(ctx, renderer) -> PIL.Image`` for the
true-alpha path (``attach.render`` + the Win32 layered window, see
``attach.layered``). The overlay resolves the backend class by pack id via
``attach.render.get_rgba_renderer``; packs without an entry keep painting on
Tk, so the two backends can be adopted one pack at a time. ``hit_radius``
(normalized 0..1, default 0.5) tells the input layer which silhouette stays
clickable when the artwork moves to the click-through layered window.

Contract
--------
* ``draw`` must not keep state between frames and must not touch tkinter
  outside ``ctx.canvas``.
* It paints only onto the current canvas (the overlay clears it first) and
  every coordinate should stay inside ``0..size``.
* Colours must come from ``ctx.palette`` + :func:`blend`; never output the
  transparent key, and keep to one hue family (the pack should look coherent
  in both Catppuccin themes).
"""

from dataclasses import dataclass, field
from typing import Protocol

from ..colors import blend


@dataclass(frozen=True)
class PackContext:
    """Everything a pack needs to paint one frame."""

    canvas: object               # tkinter.Canvas (typed loosely: tkinter is lazy)
    size: int                    # window/artwork diameter in px
    palette: dict                # one entry from overlay.THEMES
    theme: str                   # "dark" | "light"
    phase: float                 # 0..2π, advanced every animation tick
    busy: bool                   # a prediction is streaming
    hover: float                 # 0..1 hover tween
    pressed: bool
    blinking: bool
    # Free-running seconds since the launcher first appeared. ``phase`` wraps
    # every few seconds, so packs whose cycles are longer (rotating lashes,
    # pulse waves, glitch schedulers) read the monotonic clock instead.
    clock: float = 0.0
    # Seconds since the last busy/idle switch. The reference mascot plays a
    # two-burst glitch transition for ~0.26 s after an expression change; a
    # pack can use this to do the same without keeping state between frames.
    state_age: float = 999.0
    # 0.4× (calm) … 1.6× (energetic). The overlay scales the animation clock by
    # it; packs can also scale their effect amplitudes to match.
    intensity: float = 1.0
    # False disables fault/glitch effects in packs that draw them (Fairy Eye's
    # threads/blocks and transition bursts). Breathing/lashes keep running.
    glitch: bool = True


class BallPack(Protocol):
    """Structural interface; packs do not need to inherit from anything."""

    id: str
    label: str
    label_en: str
    # Normalized click silhouette for the RGBA path (see the module docstring).
    hit_radius: float = 0.5

    def draw(self, ctx: PackContext) -> None:  # pragma: no cover - protocol
        ...


# ── Geometry helpers (normalized 0..1 → canvas pixels) ─────────────────────

def points(
    shape,
    size: int,
    *,
    dx: float = 0.0,
    dy: float = 0.0,
    scale: float = 1.0,
    origin: tuple[float, float] = (0.5, 0.5),
) -> list[float]:
    """Normalized points → flat canvas coordinates, scaled around ``origin``."""
    ox, oy = origin
    out: list[float] = []
    for x, y in shape:
        px = ox + (x - ox) * scale
        py = oy + (y - oy) * scale
        out.extend((px * size + dx, py * size + dy))
    return out


def box(
    rect,
    size: int,
    *,
    dx: float = 0.0,
    dy: float = 0.0,
    scale: float = 1.0,
    origin: tuple[float, float] = (0.5, 0.5),
) -> tuple[float, float, float, float]:
    """Normalized ``(x0, y0, x1, y1)`` → the 4 coords ``create_oval`` wants."""
    x0, y0, x1, y1 = rect
    coords = points(((x0, y0), (x1, y1)), size, dx=dx, dy=dy, scale=scale, origin=origin)
    return coords[0], coords[1], coords[2], coords[3]


def circle_box(cx: float, cy: float, r: float) -> tuple[float, float, float, float]:
    """Normalized circle → its bounding box."""
    return cx - r, cy - r, cx + r, cy + r


def rotate_about(
    x: float, y: float, cx: float, cy: float, degrees: float
) -> tuple[float, float]:
    """Rotate a normalized point around a pivot (canvas y grows downwards)."""
    import math

    rad = math.radians(degrees)
    cos_r, sin_r = math.cos(rad), math.sin(rad)
    dx, dy = x - cx, y - cy
    return cx + dx * cos_r - dy * sin_r, cy + dx * sin_r + dy * cos_r


def rotated(shape, pivot: tuple[float, float], degrees: float):
    """Rotate a normalized shape around ``pivot``."""
    cx, cy = pivot
    return tuple(rotate_about(x, y, cx, cy, degrees) for x, y in shape)


def diamond(cx: float, cy: float, r: float):
    """A normalized diamond (rotated square) — the packs' particle shape."""
    return ((cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy))


# ── Palette helper ─────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Tones:
    """A one-hue ramp derived from the theme accent.

    Keeping every colour on this ramp is what keeps the launcher coherent in
    both themes: no complementary accents (e.g. pink next to blue).
    """

    accent: str
    surface: str
    bg: str
    base: str    # main shape fill
    deep: str    # fins / shadowed parts
    rim: str     # outline / pupil
    light: str   # rim bands, highlights
    pale: str    # eye sclera, near-white tinted with the accent
    glow: str    # halos / particles


def tones(palette: dict, *, hover: float = 0.0, pressed: bool = False) -> Tones:
    """Derive the tonal ramp for one frame from the active theme palette."""
    accent = palette["accent"]
    surface = palette["surface"]
    base = blend(accent, surface, 0.18)
    if hover > 0.0:
        base = blend(base, accent, 0.16 * hover)
    if pressed:
        base = blend(base, "#000000", 0.10)
    return Tones(
        accent=accent,
        surface=surface,
        bg=palette["bg"],
        base=base,
        deep=blend(accent, "#000000", 0.42),
        rim=blend(accent, "#000000", 0.26),
        light=blend(accent, "#ffffff", 0.22),
        pale=blend("#ffffff", accent, 0.14),
        glow=blend(surface, accent, 0.38),
    )
