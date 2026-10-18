"""「Fairy 妖精」— a holographic AI-core icon inspired by Fairy from ZZZ.

The design is an original fan-made recreation of the character's visual motifs
(blue holographic rings, white aperture, dark spiral core), not official art.
It deliberately uses its own fixed palette (deep navy + electric blue + pale
white) instead of the theme accent, because the blue hologram *is* the
character's identity; the dark circular plate keeps it readable on both light
and dark desktops.

Motion: HUD rings rotate, a scan bar sweeps the plate, the aperture dot
breathes, and while a prediction streams the rings speed up and glitch slices
flicker across the hologram. Hover adds a rotating outer aura; press scales the
whole plate down a touch.
"""

import math

from ..colors import blend
from .base import PackContext, box, circle_box, diamond, points

# ── Fixed Fairy palette (not derived from the UI theme) ────────────────────
_PLATE = "#050b16"
_CORE = "#02060e"
_SEP = "#040c1c"
_BLUE = "#2e86ff"
_BRIGHT = "#5ab4ff"
_CYAN = "#8fdcff"
_PALE = "#eaf6ff"

# ── Geometry (normalized) ──────────────────────────────────────────────────
_PLATE_R = 0.418
_GLOW_RINGS = (
    (0.372, 0.055),
    (0.351, 0.070),
    (0.330, 0.085),
    (0.309, 0.105),
    (0.288, 0.125),
)
_GUIDE_RING = (0.312, 0.272)
_SEP_R = 0.249
_WHITE_R = 0.228
_CORE_R = 0.116
_SPIRAL_R = 0.055
_DOT_OFFSET = 0.046
_DOT_R = 0.030


def _chord(cx: float, cy: float, r: float, y: float):
    """Horizontal chord of a circle at ``y`` → (x0, x1), or None."""
    dy = y - cy
    if abs(dy) >= r:
        return None
    half = math.sqrt(r * r - dy * dy)
    return cx - half, cx + half


class FairyPack:
    """Blue holographic AI-core emblem with HUD rings and glitch slices."""

    id = "fairy"
    label = "Fairy 妖精"
    label_en = "Fairy"

    def draw(self, ctx: PackContext) -> None:
        cv = ctx.canvas
        s = ctx.size
        cx = cy = 0.5
        phase = ctx.phase
        busy = ctx.busy

        scale = 0.965 if ctx.pressed else 1.0 + 0.03 * ctx.hover
        pale = _PALE
        if ctx.hover > 0.01:
            # Hover slightly lifts the whole palette toward white.
            pale = blend(_PALE, "#ffffff", 0.2 * ctx.hover)
        blue = blend(_BLUE, pale, 0.18 * ctx.hover)
        bright = blend(_BRIGHT, pale, 0.18 * ctx.hover)

        def oval(rect, fill="", outline="", width=1):
            cv.create_oval(*box(rect, s, scale=scale), fill=fill, outline=outline, width=width)

        def line(x0, y0, x1, y1, colour, width=1):
            cv.create_line(
                *points(((x0, y0), (x1, y1)), s, scale=scale),
                fill=colour, width=width,
            )

        # ── dark plate + rim ──
        plate = circle_box(cx, cy, _PLATE_R)
        oval(plate, fill=_PLATE)
        for radius, tint in _GLOW_RINGS:
            pulse = 0.012 * math.sin(phase * 0.9 + radius * 20)
            oval(circle_box(cx, cy, radius), fill=blend(_PLATE, _BLUE, tint + pulse))
        for radius in _GUIDE_RING:
            oval(
                circle_box(cx, cy, radius),
                outline=blend(_BLUE, _CYAN, 0.45), width=max(1, round(s * 0.005)),
            )
        # dark separation ring, then a bright hairline framing the aperture
        oval(circle_box(cx, cy, _SEP_R), outline=_SEP, width=max(1, round(s * 0.012)))
        oval(
            circle_box(cx, cy, 0.242),
            outline=blend(_BLUE, _PALE, 0.25), width=max(1, round(s * 0.004)),
        )

        # ── rotating HUD arcs ──
        spin = math.degrees(phase) * (2.2 if busy else 0.8)
        arcs = (
            (0.392, spin, 104, 62, blue, max(1, round(s * 0.006))),
            (0.356, -spin * 1.2, 88, 46, blend(blue, pale, 0.35), max(1, round(s * 0.004))),
            (0.326, spin * 0.7 + 210, 90, 52, blend(blue, _PLATE, 0.25), max(1, round(s * 0.003))),
        )
        for radius, start, extent, gap, colour, width in arcs:
            cv.create_arc(
                *box(circle_box(cx, cy, radius), s, scale=scale),
                start=start % 360, extent=extent, style="arc",
                outline=colour, width=width,
            )
            cv.create_arc(
                *box(circle_box(cx, cy, radius), s, scale=scale),
                start=(start + 180 + gap) % 360, extent=max(24, extent * 0.45),
                style="arc", outline=colour, width=width,
            )

        # ── scanlines (clipped by chords) + sweeping scan bar ──
        step = _PLATE_R * 0.09
        y = cy - _PLATE_R + step
        while y < cy + _PLATE_R:
            span = _chord(cx, cy, _PLATE_R * 0.985, y)
            if span:
                line(span[0], y, span[1], y, blend(_PLATE, _BLUE, 0.04), 1)
            y += step
        bar_y = cy + math.sin(phase * 0.75) * _PLATE_R * 0.82
        span = _chord(cx, cy, _PLATE_R * 0.985, bar_y)
        if span:
            line(span[0], bar_y, span[1], bar_y, blend(blue, _PALE, 0.55),
                 max(1, round(s * 0.006)))
            # A second, dimmer line two pixels below (normalized offset).
            line(span[0], bar_y + 2.0 / s, span[1], bar_y + 2.0 / s,
                 blend(_PLATE, _BLUE, 0.30), 1)

        # ── glitch slices while busy (and a flicker when the UI asks to blink) ──
        glitch_count = 3 if busy else (1 if ctx.blinking else 0)
        for index in range(glitch_count):
            gy = cy + math.sin(phase * 2.3 + index * 2.1) * _PLATE_R * 0.62
            span = _chord(cx, cy, _PLATE_R * 0.96, gy)
            if not span:
                continue
            shift = math.sin(phase * 5.0 + index) * 0.02
            line(span[0] + shift, gy, span[1] - 0.08 + shift, gy,
                 blend(bright, _PALE, 0.55), max(1, round(s * 0.004)))

        # ── white aperture, dark core, spiral + dot ──
        oval(circle_box(cx, cy, _WHITE_R), fill=pale)
        oval(circle_box(cx, cy, _CORE_R), fill=_CORE,
             outline=blend(_BLUE, _CORE, 0.55), width=max(1, round(s * 0.003)))
        cv.create_arc(
            *box(circle_box(cx, cy, _SPIRAL_R), s, scale=scale),
            start=200, extent=250, style="arc", outline=blue,
            width=max(1, round(s * 0.008)),
        )
        dot_r = _DOT_R * (1.0 + 0.06 * math.sin(phase * 2.0))
        oval(
            circle_box(cx + _DOT_OFFSET, cy + _DOT_OFFSET, dot_r),
            fill=pale,
        )

        # ── rim on top + hover aura + busy satellites ──
        oval(plate, outline=blend(_BLUE, _PLATE, 0.35), width=max(1, round(s * 0.004)))
        if ctx.hover > 0.02:
            for index, radius in ((0, 0.452), (1, 0.472)):
                start = (spin * 1.4 + index * 150) % 360
                cv.create_arc(
                    *box(circle_box(cx, cy, radius), s, scale=scale),
                    start=start, extent=58 - index * 16, style="arc",
                    outline=blend(_BLUE, _PALE, 0.45),
                    width=max(1, round(s * 0.003)),
                )
        if busy:
            for index in range(2):
                angle = math.radians(-spin * 1.6 + index * 180)
                dx = cx + 0.312 * math.cos(angle)
                dy = cy + 0.312 * math.sin(angle)
                cv.create_polygon(
                    *points(diamond(dx, dy, 0.014), s, scale=scale),
                    fill=_PALE, outline="",
                )
