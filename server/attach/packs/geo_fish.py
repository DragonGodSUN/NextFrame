"""「几何鱼」— the default animation pack: a modern, geometric fat fish.

Design notes
------------
* One hue family only: the body is a tonal ramp derived from the theme accent
  (``tones()``); no pink/cheek, no complementary colour clash.
* Geometric primitives only: a circle body, sharp triangular tail/fins, a
  concentric-ring eye, flat colour bands. No gradients, no emoji glyphs.
* The artwork fills the window (tail tip at x≈0.97, fins at y≈0.06/0.96), so
  the same configured diameter reads noticeably larger than the old icon.
* Motion: the tail fan opens/closes like scissors, the fish bobs, a thin accent
  scan-arc orbits the body and blinks; while a prediction streams the arc
  speeds up, the tail flaps harder and geometric particles rise from the snout.
"""

import math

from ..colors import blend
from .base import (
    PackContext,
    box,
    circle_box,
    diamond,
    points,
    rotated,
    tones,
)

# ── Geometry (normalized 0..1 in the square canvas) ────────────────────────
_BODY_CX, _BODY_CY, _BODY_R = 0.41, 0.50, 0.325
_TAIL_PIVOT = (0.70, 0.50)
_TAIL_UPPER = ((0.67, 0.445), (0.94, 0.215), (0.855, 0.50))
_TAIL_LOWER = ((0.67, 0.555), (0.94, 0.785), (0.855, 0.50))
_DORSAL = ((0.255, 0.275), (0.405, 0.075), (0.555, 0.245))
_VENTRAL = ((0.265, 0.755), (0.405, 0.945), (0.555, 0.765))
_EYE_CX, _EYE_CY, _EYE_R = 0.285, 0.415, 0.065
_PUPIL_R = 0.030
# Gill: a short geometric curve behind the head.
_GILL = ((0.185, 0.380), (0.210, 0.500), (0.185, 0.620))
# Scanning arc + satellite dots orbit the body, just outside its rim.
_ORBIT_R = 0.36
_ORBIT_DOT_R = 0.020
# Hover halo radii (pulse a little so it feels alive). The halo is centred on
# the body (x=0.41), so it must stay clear of the left canvas edge.
_HALO_R = 0.345
_HALO_SPREAD = 0.026


def _bottom_half(cx: float, cy: float, r: float, steps: int = 24):
    """Polygon of a circle's lower half (flat chord across the middle)."""
    return tuple(
        (cx + r * math.cos(math.pi * i / steps),
         cy + r * math.sin(math.pi * i / steps))
        for i in range(steps + 1)
    )


class GeoFishPack:
    """Modern geometric fat fish with an orbiting scan arc."""

    id = "geo-fish"
    label = "几何鱼"
    label_en = "Geo fish"

    def draw(self, ctx: PackContext) -> None:
        cv = ctx.canvas
        s = ctx.size
        p = ctx.palette
        t = tones(p, hover=ctx.hover, pressed=ctx.pressed)

        phase = ctx.phase
        busy = ctx.busy
        # Scissor tail: idle ±4°, busy ±7.5°.
        wag = math.sin(phase) * (4.0 + 3.5 * busy)
        # Gentle float; press sinks a pixel.
        bob = math.sin(phase * 2.0) * max(1.0, s * 0.018)
        if ctx.pressed:
            bob += 1.0
        # Hover inflates slightly, press squashes.
        k = 0.965 if ctx.pressed else 1.0 + 0.035 * ctx.hover

        # ── Hover halo: two concentric pulses, drawn behind everything ──
        if ctx.hover > 0.02:
            for index, alpha in ((0.0, 0.30), (1.0, 0.14)):
                r = _HALO_R + _HALO_SPREAD * index + 0.012 * math.sin(phase + index)
                cv.create_oval(
                    *box(circle_box(_BODY_CX, _BODY_CY, r), s, dy=bob, scale=k),
                    fill="",
                    outline=blend(t.surface, t.accent, alpha * ctx.hover),
                    width=1,
                )

        # ── Tail: two sharp triangles scissoring around the base ──
        fin_fill = blend(t.base, t.deep, 0.45)
        cv.create_polygon(
            *points(rotated(_TAIL_UPPER, _TAIL_PIVOT, wag), s, dy=bob, scale=k),
            fill=fin_fill, outline=t.rim, width=1,
        )
        cv.create_polygon(
            *points(rotated(_TAIL_LOWER, _TAIL_PIVOT, -wag), s, dy=bob, scale=k),
            fill=fin_fill, outline=t.rim, width=1,
        )
        # ── Dorsal + ventral fins (behind the body) ──
        for fin in (_DORSAL, _VENTRAL):
            cv.create_polygon(
                *points(fin, s, dy=bob, scale=k),
                fill=fin_fill, outline=t.rim, width=1,
            )

        # ── Body: flat fill, two-tone lower segment, thin rim ──
        body = box(circle_box(_BODY_CX, _BODY_CY, _BODY_R), s, dy=bob, scale=k)
        cv.create_oval(*body, fill=t.base, outline=t.rim,
                       width=max(1, round(s * 0.026)))
        # Flat colour block across the belly (modern icon language), then a
        # small geometric gill curve behind the head.
        cv.create_polygon(
            *points(_bottom_half(_BODY_CX, _BODY_CY, _BODY_R * 0.96),
                    s, dy=bob, scale=k),
            fill=blend(t.base, t.deep, 0.22), outline="",
        )
        cv.create_line(
            *points(_GILL, s, dy=bob, scale=k),
            fill=t.rim, width=max(1, round(s * 0.014)), smooth=True,
        )

        # ── Eye: pale sclera + solid pupil; a flat dash while blinking ──
        if ctx.blinking:
            cv.create_line(
                *points(((_EYE_CX - _EYE_R, _EYE_CY),
                         (_EYE_CX + _EYE_R, _EYE_CY)), s, dy=bob, scale=k),
                fill=t.rim, width=max(1, round(s * 0.022)),
            )
        else:
            cv.create_oval(
                *box(circle_box(_EYE_CX, _EYE_CY, _EYE_R), s, dy=bob, scale=k),
                fill=t.pale, outline=t.rim, width=max(1, round(s * 0.014)),
            )
            cv.create_oval(
                *box(circle_box(_EYE_CX + 0.008, _EYE_CY, _PUPIL_R), s, dy=bob, scale=k),
                fill=t.rim, outline="",
            )

        # ── Dynamic layer: one short scan arc + satellite dots ──
        spin = math.degrees(phase) * (1.6 if busy else 0.8)
        arc_box = box(circle_box(_BODY_CX, _BODY_CY, _ORBIT_R), s, dy=bob, scale=k)
        cv.create_arc(
            *arc_box, start=spin % 360, extent=90 + 50 * busy, style="arc",
            outline=t.light if not busy else t.accent,
            width=max(1, round(s * 0.028)),
        )
        dot_count = 3 if busy else 1
        for index in range(dot_count):
            angle = math.radians(spin * 1.5 + index * (360 / dot_count))
            cx = _BODY_CX + _ORBIT_R * math.cos(angle)
            cy = _BODY_CY + _ORBIT_R * math.sin(angle)
            cv.create_oval(
                *box(circle_box(cx, cy, _ORBIT_DOT_R), s, dy=bob, scale=k),
                fill=t.accent if index == 0 else t.glow, outline="",
            )

        # ── Busy particles: geometric diamonds rising from the snout ──
        if busy:
            for index in range(3):
                tp = ((phase / (2 * math.pi)) + index / 3) % 1.0
                px = 0.14 + 0.10 * tp
                py = 0.30 - 0.24 * tp
                r = max(0.012, 0.024 * (1.0 - 0.45 * tp))
                cv.create_polygon(
                    *points(diamond(px, py, r), s, dy=bob * 0.5, scale=k),
                    fill=t.light, outline="",
                )
