"""「轨道环」— an abstract pack that proves the animation interface.

No fish, just geometry: concentric rings, a rotating accent arc, satellite
dots and a pulsing core. It shares the exact same drawing contract as the
default pack (``PackContext`` in, one frame out), so switching packs is a
config value, not a code change.
"""

import math

from ..colors import blend
from .base import PackContext, box, circle_box, diamond, points, tones

_CX, _CY = 0.5, 0.5
_RINGS = (0.40, 0.30, 0.19)
_CORE_R = 0.115
_DOT_R = 0.022


class OrbitPack:
    """Concentric geometric orbit with a rotating accent arc."""

    id = "orbit"
    label = "轨道环"
    label_en = "Orbit"

    def draw(self, ctx: PackContext) -> None:
        cv = ctx.canvas
        s = ctx.size
        t = tones(ctx.palette, hover=ctx.hover, pressed=ctx.pressed)
        phase = ctx.phase
        busy = ctx.busy

        bob = math.sin(phase) * max(1.0, s * 0.012)
        if ctx.pressed:
            bob += 1.0
        k = 0.965 if ctx.pressed else 1.0 + 0.03 * ctx.hover
        # The supported minimum dropped to 32 px: keep the bob from pushing the
        # hover rings (the widest artwork) outside the canvas.
        max_bob = max(0.0, (0.5 - (_RINGS[0] + 0.058) * k)) * s * 0.9
        bob = max(-max_bob, min(max_bob, bob))

        # Hover halo: pulsing rings outside the artwork.
        if ctx.hover > 0.02:
            for index in range(2):
                r = _RINGS[0] + 0.025 * (index + 1) + 0.008 * math.sin(phase + index)
                cv.create_oval(
                    *box(circle_box(_CX, _CY, r), s, dy=bob, scale=k),
                    fill="", outline=blend(t.surface, t.accent, (0.28 - 0.1 * index) * ctx.hover),
                    width=1,
                )

        # Static rings (tonal ramp).
        for index, radius in enumerate(_RINGS):
            cv.create_oval(
                *box(circle_box(_CX, _CY, radius), s, dy=bob, scale=k),
                fill="", outline=blend(t.surface, t.accent, 0.55 - 0.16 * index),
                width=max(1, round(s * 0.012)),
            )

        # Core: flat disc + inner void.
        cv.create_oval(
            *box(circle_box(_CX, _CY, _CORE_R), s, dy=bob, scale=k),
            fill=t.base, outline=t.rim, width=max(1, round(s * 0.026)),
        )
        pulse = 1.0 + (0.10 * math.sin(phase * 2.0) if busy else 0.0)
        cv.create_oval(
            *box(circle_box(_CX, _CY, _CORE_R * 0.45 * pulse), s, dy=bob, scale=k),
            fill=t.rim, outline="",
        )

        # Rotating arcs on the outer and middle rings.
        spin = math.degrees(phase) * (2.2 if busy else 1.0)
        outer = box(circle_box(_CX, _CY, _RINGS[0]), s, dy=bob, scale=k)
        cv.create_arc(
            *outer, start=spin % 360, extent=150 + 60 * busy, style="arc",
            outline=t.accent if busy else t.light, width=max(1, round(s * 0.04)),
        )
        middle = box(circle_box(_CX, _CY, _RINGS[1]), s, dy=bob, scale=k)
        cv.create_arc(
            *middle, start=(-spin * 1.4) % 360, extent=60, style="arc",
            outline=t.glow, width=max(1, round(s * 0.024)),
        )

        # Satellite dots: one idle, three while busy.
        count = 3 if busy else 2
        for index in range(count):
            angle = math.radians(-spin * 1.6 + index * (360 / count))
            sx = _CX + _RINGS[1] * math.cos(angle)
            sy = _CY + _RINGS[1] * math.sin(angle)
            cv.create_oval(
                *box(circle_box(sx, sy, _DOT_R), s, dy=bob, scale=k),
                fill=t.accent if index == 0 else t.glow, outline="",
            )

        # Busy: a ring of small diamonds expanding outwards.
        if busy:
            for index in range(3):
                tp = ((phase / (2 * math.pi)) + index / 3) % 1.0
                r = _RINGS[2] + 0.16 * tp
                angle = math.radians(spin + index * 120)
                dx = _CX + r * math.cos(angle)
                dy = _CY + r * math.sin(angle)
                size = max(0.008, 0.02 * (1.0 - 0.5 * tp))
                cv.create_polygon(
                    *points(diamond(dx, dy, size), s, dy=bob, scale=k),
                    fill=t.light, outline="",
                )
