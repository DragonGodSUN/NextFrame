"""「Fairy 之眼」Pillow RGBA renderer — the true-alpha backend (upgrade M1).

Same upstream as :mod:`attach.packs.fairy_eye` (Fairy-DSH ``dsh-fairy-visual``,
Apache-2.0) but drawn into a Pillow RGBA image instead of Tk's colour-key
canvas, so every soft effect the SVG paints is reproduced for real:

* the disc's *diagonal* linear gradient (affine-sampled, not chord bands);
* the sclera / highlight / outer-rim radial gradients as exact per-pixel
  alpha profiles (``Image.radial_gradient`` radius field + stop LUT);
* the halo glow behind the disc as one smooth radial fade out to r=124 (the
  upstream hairline streaks read as broken dashed lines on a dark desktop,
  so per user feedback 0.3.8 paints the same profile without line texture);
* the 2.78× lash pulse as five real translucent strokes (clipped by the
  window edge, like the plan's 「按窗口裁切」);
* ``thinking`` / ``comforting`` lids as genuine clip masks (not lash-colour
  fills), the eye-flicker as a translucent white wash, and the two glitch
  modes as row displacement (threads) / shifted slice clones (blocks).

Stage model
-----------
The upstream SVG stage is 160×160 units centred on (80, 80). The renderer
maps a square canvas of ``size`` px (supersampled ``supersample``×) onto
``160 + 2·pad`` stage units — ``pad`` leaves transparent room around the disc
for the pulse ring / halo field when the layered window is bigger than the
icon (M2 decides; the default ``pad=0`` matches the Tk window framing).

Hover / press zoom is *not* baked into the cached layers: it is folded into
the single final downscale transform, so hovering never invalidates caches.

Determinism: the renderer is stateless — glitch pulses, noise seeds and the
fault scheduler derive every random value from ``_rand(seed)`` (the same hash
the Tk pack uses), so a given ``(clock, state…)`` tuple always renders the
same frame. That is what the contract tests and the capture tool rely on.

Timing notes (M1): the fault scheduler intentionally reuses the Tk pack's
deterministic constants (same ``fault_clock`` search as
``fairy-eye-upgrade/tools/capture_frame.py``) so before/after frames line up;
amplitudes already follow upstream. Blink scheduling stays with the overlay
(``blinking`` flag) — retuning windows/rates is M3 work.
"""

from __future__ import annotations

import math

from PIL import Image, ImageChops, ImageDraw, ImageEnhance

from ..packs.fairy_eye import (
    _DISC_A,
    _DISC_B,
    _DISC_MID,
    _EYE_CYCLE,
    _FAULT_LENGTH,
    _FAULT_PULSE,
    _HALO,
    _IRIS,
    _LASH,
    _LASH_TURN,
    _LAYER3,
    _PULSE_CYCLE,
    _PUPIL,
    _RIM,
    _SCLERA,
    _WHITE,
    _clamp,
    _interp,
    _lerp,
    _rand,
)

# ── Stage geometry (mascot-geometry.js / mascot-eye-svg.js, stage units) ───
_STAGE = 160.0
_C = 80.0                    # stage centre

_DISC_R = 68.0
_DISC_STROKE = 1.2
_DISC_CLIP_R = 67.0          # clipPath r = outerDiscRadius − 1
_OUTER_HALO_R = 79.0
_LASH_CIRCLE_R = 51.75
_LASH_SQUARE_HALF = 43.0     # 86×86 rect
_LASH_RX = 2.0               # rect rx≈2 → rounded corners
_LASH_STATIC_ANGLE = 3.0     # the SVG's rotate(3 80 80)
_SCLERA_R = 48.0
_SCLERA_CONTACT_W = 0.8
_SCLERA_HALO_R = 56.0
_LAYER3_R = 33.0
_LAYER2_R = 24.15
_IRIS_R = 23.5
_INNER_RING_R = 16.6         # hairline stroke the Tk build dropped
_INNER_RING_W = 0.1
_PUPIL_R = 16.0
_HIGHLIGHT_C = (98.0, 100.5)
_HIGHLIGHT_R = 11.0
_HIGHLIGHT_HALO_R = 18.0
_FLICKER_R = 68.6            # outerVisibleEdge = 68 + 1.2/2
_HALO_MASK_R = 124.0         # the hairline field's radial fade radius
_EYE_SCALE = 0.90            # `.dsh-fairy-eye { transform: scale(.9) }`

# Halos' visible edge / halo radius — where each radial gradient peaks.
_OUTER_HALO_PEAK = _FLICKER_R / _OUTER_HALO_R          # .8684
_SCLERA_HALO_PEAK = (_SCLERA_R + _SCLERA_CONTACT_W / 2) / _SCLERA_HALO_R  # .8643
_HIGHLIGHT_HALO_PEAK = _HIGHLIGHT_R / _HIGHLIGHT_HALO_R  # .6111

# ── Colours (fixed Fairy blue per the theme decision; light theme only
#    swaps halo colours upstream, which we deliberately do not follow) ──────
_PULSE = "#f4fdff"           # lash-pulse strokes
_FLICKER = "#ffffff"         # eye-flicker wash
_HALO_LINE = "#c9efff"       # hairline field (currentColor on .dsh-fairy-halo)

# Outer-rim ring gradient stops (mascot-eye-svg.js, --dsh-fairy-outer-halo).
_OUTER_RING_STOPS = (
    (0.80, 0.0), (0.84, 0.10), (_OUTER_HALO_PEAK, 0.28), (0.90, 0.18),
    (0.95, 0.06), (0.99, 0.02), (1.0, 0.0),
)
# Sclera halo stops, including the .864 peak the Tk table folds away.
_SCLERA_STOPS = (
    (0.82, 0.0), (_SCLERA_HALO_PEAK, 0.22), (0.875, 0.28), (0.89, 0.19),
    (0.91, 0.11), (0.94, 0.07), (0.96, 0.035), (1.0, 0.0),
)
_HIGHLIGHT_STOPS = (
    (0.53, 0.0), (0.56, 0.16), (_HIGHLIGHT_HALO_PEAK, 0.43), (0.72, 0.19),
    (0.77, 0.12), (0.83, 0.055), (0.89, 0.02), (0.96, 0.004), (1.0, 0.0),
)
# Hairline-field fade mask (mascot-effects-svg.js, luminance stops of the
# r=124 radial). Inside .44 the mask is black — hidden — but that region is
# behind the opaque disc anyway.
_HALO_FADE_STOPS = (
    (0.0, 0.0), (0.44, 0.0), (0.45, 0.08), (0.46, 0.30), (0.47, 0.65),
    (0.48, 1.0), (0.52, 0.72), (0.56, 0.56), (0.60, 0.44), (0.65, 0.30),
    (0.71, 0.19), (0.77, 0.135), (0.83, 0.09), (0.89, 0.058), (0.90, 0.052),
    (0.91, 0.046), (0.92, 0.039), (0.93, 0.032), (0.94, 0.025), (0.95, 0.019),
    (0.96, 0.013), (0.97, 0.0075), (0.98, 0.0035), (0.99, 0.001), (1.0, 0.0),
)

# ── Timing ──────────────────────────────────────────────────────────────────
_PULSE_KEYFRAMES = ((0.0, 0.0), (0.05, 0.72), (0.12, 0.52), (0.20, 0.19), (0.27, 0.0))
_PULSE_STROKES = (  # (stroke width, opacity) of the five r=52 circles
    (20.0, 0.05), (16.0, 0.06), (12.0, 0.08), (8.0, 0.10), (4.5, 0.09),
)
_PULSE_LAYER_OPACITY = 0.92
_PULSE_END = 0.27            # opacity reaches 0 here; scale keeps easing to .36

# Glitch amplitudes in stage units (feDisplacementMap scale and the block
# clones' translateX are user-space units in the SVG; the CSS-variable
# signal transform likewise). Transition bursts are stronger upstream.
_THREADS_SCALE = (17.0, 29.0)          # idle: displacement scale → ±scale/2
_THREADS_SCALE_TRANS = (30.0, 46.0)
_BLOCKS_SHIFT = (1.4, 3.0)             # idle: per-slice |offset|
_BLOCKS_SHIFT_TRANS = (4.2, 6.8)
_SIGNAL_SHIFT = (0.9, 1.6)             # steady / transition translateX (±)
_SIGNAL_SKEW = (0.24, 0.32)            # degrees (±)
_SIGNAL_BRIGHT = ((1.02, 1.14), (1.06, 1.18))
_SIGNAL_CONTRAST = ((1.02, 1.16), (1.08, 1.22))

# Upstream two-burst state transition, stateless on ``state_age``:
# 2 threads pulses @40 ms → 28 ms tail → 6 pulses (2 blocks + 4 threads)
# @40 ms → 28 ms tail.  (The Tk pack compresses this to 0.26 s / 8.)
_TRANS_BURST1 = 2 * 0.040               # 0.080
_TRANS_GAP = 0.028
_TRANS_BURST2_START = _TRANS_BURST1 + _TRANS_GAP            # 0.108
_TRANS_BURST2_END = _TRANS_BURST2_START + 6 * 0.040         # 0.348
_TRANS_END = _TRANS_BURST2_END + _TRANS_GAP                 # 0.376
_TRANS_STEP = 0.040

# r=52 pulse base radius (PULSE_SVG circles) and the four breathing leads
# (mascot-runtime.js renderMotionFrame leadMs values, in seconds).
_PULSE_BASE_R = 52.0
_LEAD_S = (0.0, 0.045, 0.090, 0.180)


def _hex_rgb(colour: str) -> tuple[int, int, int]:
    return int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16)


def _mix255(from_hex: str, to_hex: str, t: float) -> tuple[int, int, int]:
    t = _clamp(t)
    a, b = _hex_rgb(from_hex), _hex_rgb(to_hex)
    return (
        round(a[0] + (b[0] - a[0]) * t),
        round(a[1] + (b[1] - a[1]) * t),
        round(a[2] + (b[2] - a[2]) * t),
    )


def _bezier(u: float, x1: float, y1: float, x2: float, y2: float) -> float:
    """cubic-bezier(x1,y1,x2,y2) evaluated at progress ``u`` (bisection)."""
    u = _clamp(u)
    low, high = 0.0, 1.0
    t = u
    for _ in range(16):
        t = (low + high) / 2.0
        x = 3.0 * (1.0 - t) ** 2 * t * x1 + 3.0 * (1.0 - t) * t * t * x2 + t ** 3
        if x < u:
            low = t
        else:
            high = t
    t = (low + high) / 2.0
    return 3.0 * (1.0 - t) * t * t * y2 + t ** 3 + 3.0 * (1.0 - t) ** 2 * t * y1


def _breath(clock: float, lead: float = 0.0) -> float:
    """Eye breathing 0→1→0 over 1.44 s, eased like the reference clock."""
    p = ((clock + lead) / _EYE_CYCLE) % 1.0
    v = p * 2.0 if p <= 0.5 else 2.0 - p * 2.0
    return _bezier(v, 0.72, 0.0, 0.28, 1.0)


def _pulse_opacity(u: float) -> float:
    """Per-segment bezier-eased opacity keyframes of the lash pulse."""
    if u >= _PULSE_KEYFRAMES[-1][0]:
        return 0.0
    for (u0, v0), (u1, v1) in zip(_PULSE_KEYFRAMES, _PULSE_KEYFRAMES[1:]):
        if u <= u1:
            local = (u - u0) / (u1 - u0)
            return _lerp(v0, v1, _bezier(local, 0.42, 0.0, 0.22, 1.0))
    return 0.0


def _pulse_scale(u: float) -> float:
    """Pulse ring scale .98 → 2.78 (single eased run over 0..36 %)."""
    if u >= 0.36:
        return 2.78
    return _lerp(0.98, 2.78, _bezier(u / 0.36, 0.42, 0.0, 0.22, 1.0))


# Glitch scheduling (upgrade M3): the reference re-arms a fault every
# randomBetween(2300, 4600) ms. A stateless renderer partitions the clock
# into 2.3 s windows and skips half of them deterministically — gaps come
# out as 2.3 s or 4.6 s (mean 3.45 s, like the upstream mean) with a
# randomised start inside each window. (The Tk fallback pack keeps its
# 0.3.7 fixed-cycle schedule so "before" captures stay reproducible.)
_FAULT_WINDOW = 2.3


def _window_fires(window: int) -> bool:
    """Whether fault window ``window`` plays a burst.

    The coin (hashed from the window index) says fire/skip, but two windows
    may never skip in a row — ``fire(k) = coin(k) or not fire(k-1)``. The
    walk back stops at the nearest firing coin (expected two steps), and the
    parity of the distance gives the recursive answer.
    """
    index = window
    while True:
        if _rand(index * 7.3 + 1.0) < 0.5:
            return (window - index) % 2 == 0
        index -= 1


def _steady_fault(clock: float) -> tuple[bool, str, int, int]:
    """Deterministic steady-state fault schedule at ``clock`` (seconds).

    The clock is partitioned into 2.3 s windows; :func:`_window_fires`
    decides whether the window plays its burst at the window start, so gaps
    are exactly 2.3 s or 4.6 s — same mean as upstream's uniform
    randomBetween(2300, 4600) re-arm, never outside that band.
    """
    window = int(clock // _FAULT_WINDOW)
    in_window = clock - window * _FAULT_WINDOW
    if not _window_fires(window) or in_window > _FAULT_LENGTH:
        return False, "threads", 0, window
    pulse = int(in_window / _FAULT_PULSE)
    return True, ("blocks" if (window + pulse) % 2 else "threads"), pulse, window


def fault_clock(mode: str, pulse: int, *, busy: bool = False) -> float:
    """First clock inside a steady-state fault burst of the requested mode.

    Walks the same deterministic schedule :func:`_steady_fault` evaluates.
    ``busy`` is accepted for parity with the Tk capture tool but ignored —
    the reference uses one schedule for every state.
    """
    step = 0.01
    for index in range(4000):
        clock = index * step
        active, current, found, _window = _steady_fault(clock)
        if active and current == mode and found >= pulse:
            return clock + pulse * _FAULT_PULSE * 0.5
    raise ValueError(f"no {mode} fault found in the steady schedule")


class FairyEyeRenderer:
    """Renders one Fairy-eye frame into a straight-alpha RGBA image."""

    def __init__(self, size: int, supersample: int = 2, pad: float = 0.0,
                 glow: float = 1.0) -> None:
        self.size = max(8, int(size))
        self.ss = max(1, min(4, int(supersample)))
        self.pad = max(0.0, float(pad))
        # Halo glow strength (config attach_ball_glow): 0 = no glow at all,
        # 1 = the reference look, 2 = twice as bright. Baked into the two
        # static glow layers at build time — the ball recreates this renderer
        # when the setting changes (its cache key includes the value).
        self.glow = _clamp(float(glow), 0.0, 2.0)
        self.N = self.size * self.ss
        self.ppu = self.N / (_STAGE + 2.0 * self.pad)   # px per stage unit
        self._radial_src = Image.radial_gradient("L")   # 256², dist/181·255
        self._cx = self.N / 2.0
        # Small-size simplification tiers (upgrade M3), measured in the disc's
        # own pixel scale so pad/visual-window sizes stay comparable with the
        # Tk pack's thresholds: 32–40 px balls drop the decorative field /
        # pulse / scanlines entirely (the D-route pixel-simplified look);
        # <56 px keeps the field but loses the pulse ring, like the Tk pack.
        self._stage_px = self.size * _STAGE / (_STAGE + 2.0 * self.pad)
        self._tiny = self._stage_px < 44
        self._small = self._stage_px < 56
        # Static layers (pad/supersample fixed per instance).
        self._halo = None if self._tiny else self._build_halo_field()
        self._outer_ring = self._build_outer_ring()
        self._disc = self._build_disc()
        self._scanlines = None if self._tiny else self._build_scanlines()
        self._lash_square = self._build_lash_square()

    # ── coordinate helpers ───────────────────────────────────────────────
    def _x(self, u: float) -> float:
        return self._cx + (u - _C) * self.ppu

    def _bbox(self, r: float, cx: float = _C, cy: float = _C) -> tuple:
        px = r * self.ppu
        x, y = self._x(cx), self._x(cy)
        return x - px, y - px, x + px, y + px

    def _layer(self) -> Image.Image:
        return Image.new("RGBA", (self.N, self.N), (0, 0, 0, 0))

    def _circle_mask(self, r: float) -> Image.Image:
        mask = Image.new("L", (self.N, self.N), 0)
        ImageDraw.Draw(mask).ellipse(self._bbox(r), fill=255)
        return mask

    def _radial_alpha(self, diameter_px: int, stops: tuple) -> Image.Image:
        """Exact radial alpha profile as an L image of ``diameter_px``.

        ``Image.radial_gradient`` encodes distance linearly (value = dist/181·255
        in its 256-space), so a per-value LUT of the SVG stop table yields the
        same piecewise-linear alpha ramp the SVG radial gradient draws.
        """
        diameter_px = max(2, int(diameter_px))
        field = self._radial_src.resize((diameter_px, diameter_px), Image.BILINEAR)
        # value v ↔ distance fraction d/R = v/255 · 181/128 (R = 128 in source)
        lut = [round(255.0 * _interp(stops, min((v / 255.0) * (181.0 / 128.0), 1.0)))
               for v in range(256)]
        return field.point(lut)

    def _gradient_disk(self, radius: float, stops: tuple, colour: str,
                       cx: float = _C, cy: float = _C,
                       alpha_scale: float = 1.0) -> Image.Image:
        """Radial-gradient circle (colour × alpha profile) as a layer.

        ``alpha_scale`` multiplies the profile (the glow knob: values above 1
        clamp at 255, 0 produces a fully transparent layer).
        """
        d = max(2, int(round(2.0 * radius * self.ppu)))
        alpha = self._radial_alpha(d, stops)
        if alpha_scale != 1.0:
            alpha = alpha.point(
                lambda v: min(255, round(v * alpha_scale))
            )
        layer = Image.new("RGBA", (d, d), _hex_rgb(colour) + (0,))
        layer.putalpha(alpha)
        out = self._layer()
        out.alpha_composite(layer, (int(round(self._x(cx) - d / 2)),
                                    int(round(self._x(cy) - d / 2))))
        return out

    # ── static layers ────────────────────────────────────────────────────
    def _build_halo_field(self) -> Image.Image:
        """The soft radial glow around the disc (no line texture).

        Upstream paints this as a masked field of horizontal hairlines
        (``buildHaloLines``); on a dark desktop those read as broken dashed
        lines, so per user feedback (0.3.8) the same luminance fade — hidden
        inside r<.44, full brightness at the disc edge, long tail to r=124 —
        is painted as one smooth radial gradient instead. The glow knob
        (``self.glow``) scales its brightness.
        """
        return self._gradient_disk(
            _HALO_MASK_R, _HALO_FADE_STOPS, _HALO_LINE, alpha_scale=self.glow,
        )

    def _build_outer_ring(self) -> Image.Image:
        """The main SVG's r=79 outer-halo radial ring (behind the disc)."""
        return self._gradient_disk(
            _OUTER_HALO_R, _OUTER_RING_STOPS, _HALO, alpha_scale=self.glow,
        )

    def _build_disc(self) -> Image.Image:
        """Diagonal linear gradient disc + white rim, clipped to r=68."""
        # objectBoundingBox gradient (.2,0)→(.8,1) over the r=68 bbox:
        # P0 = (39.2, 12), P1 = (120.8, 148), |v|² = 81.6² + 136².
        vx, vy = 81.6, 136.0
        v2 = vx * vx + vy * vy
        strip_w = 1024
        strip = Image.new("RGB", (strip_w, 4))
        pixels = strip.load()
        for column in range(strip_w):
            t = column / (strip_w - 1.0)
            if t <= 0.54:
                colour = _mix255(_DISC_A, _DISC_MID, t / 0.54)
            else:
                colour = _mix255(_DISC_MID, _DISC_B, (t - 0.54) / 0.46)
            for row in range(4):
                pixels[column, row] = colour
        # Output (x, y) canvas px → strip column W·t(u, w), stage units
        # u = x/ppu − pad: an affine projection onto the gradient vector.
        a = strip_w * vx / (v2 * self.ppu)
        b = strip_w * vy / (v2 * self.ppu)
        c = -(strip_w / v2) * ((self.pad + 39.2) * vx + (self.pad + 12.0) * vy)
        field = strip.transform(
            (self.N, self.N), Image.AFFINE, (a, b, c, 0.0, 0.0, 2.0),
            resample=Image.BILINEAR,
        ).convert("RGBA")
        field.putalpha(self._circle_mask(_DISC_R))
        draw = ImageDraw.Draw(field)
        draw.ellipse(
            self._bbox(_DISC_R), outline=_RIM,
            width=max(1, round(_DISC_STROKE * self.ppu)),
        )
        return field

    def _build_scanlines(self) -> Image.Image:
        """The 4×4 / 1-unit scanline texture, clipped to the disc (r=67)."""
        lines = self._layer()
        draw = ImageDraw.Draw(lines)
        # Pattern tiles are anchored at stage (0, 0): lines occupy y ≡ 0 (mod 4).
        # The texture rect spans y 10..156, so the first line inside is y=12.
        alpha = round(255.0 * 0.055 * 0.42)
        for y in range(12, 153, 4):
            y_px = self._x(y)
            draw.line([(0, y_px), (self.N, y_px)],
                      fill=_hex_rgb(_HALO) + (alpha,),
                      width=max(1, round(self.ppu)))
        lines.putalpha(
            ImageChops.multiply(lines.getchannel("A"), self._circle_mask(_DISC_CLIP_R))
        )
        return lines

    def _build_lash_square(self) -> Image.Image:
        """The 86×86 rx=2 rounded square of the lash group (pre-rotation)."""
        square = self._layer()
        half = _LASH_SQUARE_HALF * self.ppu
        ImageDraw.Draw(square).rounded_rectangle(
            (self._cx - half, self._cx - half, self._cx + half, self._cx + half),
            radius=max(1.0, _LASH_RX * self.ppu), fill=_LASH,
        )
        return square

    # ── per-frame pieces ─────────────────────────────────────────────────
    def _pulse_layer(self, clock: float) -> Image.Image | None:
        if self._small:
            return None  # <56 px: the Tk pack drops the pulse ring here too
        u = (clock % _PULSE_CYCLE) / _PULSE_CYCLE
        if u >= _PULSE_END:
            return None
        opacity = _pulse_opacity(u)
        if opacity <= 0.004:
            return None
        # Cap the expansion just inside the (invisible) window edge: a ring
        # that pokes past it gets hard-clipped into broken arcs — parts of
        # the outer ring simply vanish (user feedback 0.3.8). At the cap the
        # ring holds for a moment while the opacity keyframes dissolve it.
        cap = (_C + self.pad - 4.0) / _PULSE_BASE_R
        scale = min(_pulse_scale(u), cap)
        layer = self._layer()
        draw = ImageDraw.Draw(layer)
        for stroke_w, stroke_op in _PULSE_STROKES:
            alpha = round(stroke_op * opacity * _PULSE_LAYER_OPACITY * 255.0)
            if alpha <= 0:
                continue
            draw.ellipse(
                self._bbox(_PULSE_BASE_R * scale),
                outline=_hex_rgb(_PULSE) + (alpha,),
                width=max(1, round(stroke_w * scale * self.ppu)),
            )
        return layer

    def _eye_layer(self, k_sclera: float, k3: float, k2: float, k1: float) -> Image.Image:
        """The scaled eye group: sclera + halo + contact + eyeball + highlight."""
        layer = self._layer()
        draw = ImageDraw.Draw(layer)
        draw.ellipse(self._bbox(_SCLERA_R * k_sclera), fill=_SCLERA)
        layer.alpha_composite(
            self._gradient_disk(_SCLERA_HALO_R * k_sclera, _SCLERA_STOPS, "#ffffff")
        )
        # The contact rim must *overlay* the opaque sclera, not replace its
        # alpha (a direct draw would punch a translucent ring into the eye).
        rim = self._layer()
        ImageDraw.Draw(rim).ellipse(
            self._bbox(_SCLERA_R * k_sclera), outline=(255, 255, 255, 41),
            width=max(1, round(_SCLERA_CONTACT_W * k_sclera * self.ppu)),
        )
        layer.alpha_composite(rim)
        for radius, colour in (
            (_LAYER3_R * k3, _LAYER3),
            (_LAYER2_R * k2, _SCLERA),
            (_IRIS_R * k2, _IRIS),
        ):
            draw.ellipse(self._bbox(radius), fill=colour)
        # The reference's near-invisible inner ring (r=16.6, stroke .1).
        draw.ellipse(
            self._bbox(_INNER_RING_R * k1), outline=_WHITE,
            width=max(1, round(_INNER_RING_W * k1 * self.ppu)),
        )
        draw.ellipse(self._bbox(_PUPIL_R * k1), fill=_PUPIL)
        hx = _C + (_HIGHLIGHT_C[0] - _C) * k2
        hy = _C + (_HIGHLIGHT_C[1] - _C) * k2
        layer.alpha_composite(
            self._gradient_disk(
                _HIGHLIGHT_HALO_R * k2, _HIGHLIGHT_STOPS, _WHITE, hx, hy,
            )
        )
        draw.ellipse(self._bbox(_HIGHLIGHT_R * k2, hx, hy), fill=_WHITE)
        return layer

    def _lid_mask(self, state: str, progress: float) -> Image.Image:
        """thinking / comforting clip region (curve ∪ fixed lower rect)."""
        if state == "thinking":
            ty, sy, control_y = 14.5 + progress, 0.55 + 0.45 * progress, 90.0
        else:
            ty, sy, control_y = -4.0 + 8.0 * progress, 1.0, 30.0

        def raw_y(t: float) -> float:
            return ((1.0 - t) ** 2) * 60.0 + 2.0 * (1.0 - t) * t * control_y \
                + (t ** 2) * 60.0

        mask = Image.new("L", (self.N, self.N), 0)
        draw = ImageDraw.Draw(mask)
        points = []
        for index in range(25):
            t = index / 24.0
            x = 20.0 + 120.0 * t
            y = 60.0 + ty + (raw_y(t) - 60.0) * sy
            points.append((self._x(x), self._x(y)))
        points += [(self._x(140.0), self._x(160.0)), (self._x(20.0), self._x(160.0))]
        draw.polygon(points, fill=255)
        # The fixed lower region keeps the lower eye visible when the curve
        # scales up (mascot-eye-svg.js: <rect x="0" y="108" …>).
        draw.rectangle((0, self._x(108.0), self.N, self.N), fill=255)
        return mask

    # ── glitch primitives ────────────────────────────────────────────────
    def _schedule(self, clock: float, busy: bool, glitch: bool,
                  state_age: float) -> tuple[bool, str, int, int]:
        """(active, mode, pulse_index, cycle_index) — deterministic scheduler.

        State changes replay the upstream two-burst transition on
        ``state_age``; steady state uses the windowed 2.3–4.6 s schedule
        (:func:`_steady_fault`), matching the reference's random re-arm.
        """
        if not glitch:
            return False, "threads", 0, 0
        if state_age < _TRANS_END:
            if state_age < _TRANS_BURST1:            # burst 1: threads
                return True, "threads", int(state_age / _TRANS_STEP), 0
            if state_age < _TRANS_BURST2_START:      # tail keeps the last frame
                return True, "threads", 1, 0
            if state_age < _TRANS_BURST2_END:        # burst 2: blocks ×2 + threads ×4
                index = int((state_age - _TRANS_BURST2_START) / _TRANS_STEP)
                return True, ("blocks" if index < 2 else "threads"), index, 0
            return True, "threads", 5, 0             # burst 2 tail
        return _steady_fault(clock)

    def _threads_displace(self, img: Image.Image, scale: float,
                          seed: float) -> Image.Image:
        """Row-wise horizontal displacement (feTurbulence approximation).

        The upstream noise varies quickly vertically (~2–3 units) and slowly
        horizontally (one broad wave), so each row strip gets its own smooth
        sine profile whose amplitude reaches ±scale/2 stage units.
        """
        cols = 14
        row_units = 2.8
        # The mesh must cover the WHOLE canvas — stage −pad..160+pad. Sizing
        # the grid from the bare 160 stage left the right/bottom third
        # unpadded (no patch = transparent) and wiped chunks of the icon on
        # every threads burst (user video, 0.3.8).
        span = _STAGE + 2.0 * self.pad
        col_units = span / cols
        rows = max(1, int(round(span / row_units)))
        row_units = span / rows
        # Integer shared grid edges so neighbouring patches leave no seams.
        xs = [round(self._x(-self.pad + i * col_units)) for i in range(cols + 1)]
        ys = [round(self._x(-self.pad + i * row_units)) for i in range(rows + 1)]
        # One continuous noise field: the vertical phase drifts smoothly and
        # the amplitude breathes along y (upstream baseFrequency .012/.72 —
        # one broad wave horizontally, ~3-unit ripples vertically). fractal
        # noise values cluster around .5, so the effective displacement is a
        # fraction of the filter scale: peak ±scale/4, not the theoretical
        # ±scale/2 that would tear every pulse apart.
        base_phase = _rand(seed) * 2.0 * math.pi
        drift = 0.35 + _rand(seed + 1.7) * 0.5
        amp_core = 0.35 + 0.65 * _rand(seed + 2.9)
        wavelength = 240.0 + _rand(seed + 3.1) * 300.0
        mesh = []
        for row in range(rows):
            y0 = -self.pad + row * row_units
            phase = base_phase + y0 * drift
            amplitude = amp_core * (0.55 + 0.45 * math.sin(y0 * 0.21 + base_phase * 1.3)) \
                * scale / 4.0
            for col in range(cols):
                x0 = -self.pad + col * col_units
                centre = x0 + col_units / 2.0
                offset = amplitude * math.sin(2.0 * math.pi * centre / wavelength + phase)
                sx = -offset * self.ppu
                box = (xs[col], ys[row], xs[col + 1], ys[row + 1])
                # Source quad corner order: UL, LL, LR, UR (Pillow MESH).
                mesh.append((box, (
                    box[0] + sx, box[1],
                    box[0] + sx, box[3],
                    box[2] + sx, box[3],
                    box[2] + sx, box[1],
                )))
        return img.transform(img.size, Image.MESH, mesh, resample=Image.BILINEAR)

    def _block_slices(self, img: Image.Image, strength: float,
                      seed: float) -> Image.Image:
        """Five complete-image clones clipped into shifted horizontal bands."""
        weights = [0.9 + 0.2 * _rand(seed + index * 2.7) for index in range(5)]
        total = sum(weights)
        out = img.copy()
        y = 12.0
        polarity = 1.0 if _rand(seed + 9.1) < 0.5 else -1.0
        for index in range(5):
            height = (148.0 - y) if index == 4 else 136.0 * weights[index] / total
            offset = (
                polarity if index % 2 == 0 else -polarity
            ) * (strength + 0.7 * (_rand(seed + index * 5.1) - 0.5))
            y0 = int(round(self._x(y)))
            y1 = int(round(self._x(y + height)))
            y0c, y1c = max(0, y0), min(self.N, y1)
            if y1c - y0c < 2:
                y += height
                continue
            band = img.crop((0, y0c, self.N, y1c))
            band_layer = self._layer()
            band_layer.paste(band, (int(round(offset * self.ppu)), y0c))
            out.alpha_composite(band_layer)
            y += height
        return out

    def _signal_glitch_transform(self, img: Image.Image, transition: bool,
                                 seed: float) -> Image.Image:
        """translateX + skewX + brightness/contrast on the signal group."""
        span = 1 if transition else 0
        tx = (2.0 * _rand(seed + 3.3) - 1.0) * _SIGNAL_SHIFT[span]
        skew = math.tan(math.radians(
            (2.0 * _rand(seed + 5.7) - 1.0) * _SIGNAL_SKEW[span]
        ))
        bright = _lerp(_SIGNAL_BRIGHT[span][0], _SIGNAL_BRIGHT[span][1],
                       _rand(seed + 7.9))
        contrast = _lerp(_SIGNAL_CONTRAST[span][0], _SIGNAL_CONTRAST[span][1],
                         _rand(seed + 9.7))
        shifted = img.transform(
            img.size, Image.AFFINE,
            (1.0, -skew, -tx * self.ppu + skew * self._x(_C), 0.0, 1.0, 0.0),
            resample=Image.BILINEAR,
        )
        red, green, blue, alpha = shifted.split()
        rgb = Image.merge("RGB", (red, green, blue))
        rgb = ImageEnhance.Brightness(rgb).enhance(bright)
        rgb = ImageEnhance.Contrast(rgb).enhance(contrast)
        return Image.merge("RGBA", (*rgb.split(), alpha))

    # ── frame ────────────────────────────────────────────────────────────
    def render(self, *, clock: float = 0.0, busy: bool = False, hover: float = 0.0,
               pressed: bool = False, blinking: bool = False, intensity: float = 1.0,
               glitch: bool = True, state_age: float = 999.0) -> Image.Image:
        """One straight-alpha RGBA frame, ``size``×``size`` px."""
        energy = _clamp(intensity, 0.4, 1.6)

        active, mode, pulse_index, cycle_index = self._schedule(
            clock, busy, glitch, state_age
        )
        transition = state_age < _TRANS_END

        frame = self._layer()
        if self._halo is not None:
            frame.alpha_composite(self._halo)
        pulse = self._pulse_layer(clock)
        if pulse is not None:
            frame.alpha_composite(pulse)

        # ── signal group (the glitch source): disc → lashes → eye → … ──
        signal = self._disc.copy()
        draw = ImageDraw.Draw(signal)
        draw.ellipse(self._bbox(_LASH_CIRCLE_R), fill=_LASH)
        angle = -(_LASH_STATIC_ANGLE + (clock / _LASH_TURN) * 360.0)
        signal.alpha_composite(self._lash_square.rotate(
            angle, resample=Image.BICUBIC, center=(self._cx, self._cx),
        ))

        breath = _breath(clock)
        k_sclera = _EYE_SCALE * _lerp(0.985, 0.91, _breath(clock, _LEAD_S[0]))
        k3 = _EYE_SCALE * _lerp(1.0, 0.90, _breath(clock, _LEAD_S[1]))
        k2 = _EYE_SCALE * _lerp(1.0, 0.87, _breath(clock, _LEAD_S[2]))
        k1 = _EYE_SCALE * _lerp(1.0, 0.85, _breath(clock, _LEAD_S[3]))
        eye = self._eye_layer(k_sclera, k3, k2, k1)

        lid_state = ""
        if busy:
            lid_state = "thinking"
        elif hover > 0.02:
            lid_state = "comforting"
        if lid_state:
            mask = self._lid_mask(lid_state, breath)
            eye.putalpha(ImageChops.multiply(eye.getchannel("A"), mask))
        signal.alpha_composite(eye)

        if blinking:
            # The reference's eye-flicker is a translucent white wash over the
            # disc — it must *composite*, not replace pixels (a direct fill
            # would set the disc's alpha to ~7 and hollow the artwork out).
            opacity = _lerp(0.026, 0.048, _rand(clock * 7.9 + 1.0))
            wash = self._layer()
            ImageDraw.Draw(wash).ellipse(
                self._bbox(_FLICKER_R),
                fill=_hex_rgb(_FLICKER) + (round(opacity * 255.0),),
            )
            signal.alpha_composite(wash)
        if self._scanlines is not None:
            signal.alpha_composite(self._scanlines)

        if active:
            seed = cycle_index * 11.1 + pulse_index * 7.3
            if mode == "threads":
                span = _THREADS_SCALE_TRANS if transition else _THREADS_SCALE
                scale = _lerp(span[0], span[1], _rand(seed + 1.3)) * energy
                signal = self._threads_displace(signal, scale, seed)
            else:
                span = _BLOCKS_SHIFT_TRANS if transition else _BLOCKS_SHIFT
                strength = _lerp(span[0], span[1], _rand(seed + 1.9)) * energy
                signal = self._block_slices(signal, strength, seed)
            signal = self._signal_glitch_transform(signal, transition, seed)

        frame.alpha_composite(self._outer_ring)
        frame.alpha_composite(signal)

        # Final downscale; hover/press zoom folds into the same resample.
        zoom = 0.965 if pressed else _clamp(1.0 + 0.03 * hover, 0.95, 1.05)
        if zoom == 1.0:
            return frame.resize((self.size, self.size), Image.LANCZOS)
        a = self.N / (self.size * zoom)
        c = self.N / 2.0 * (1.0 - 1.0 / zoom)
        return frame.transform(
            (self.size, self.size), Image.AFFINE, (a, 0.0, c, 0.0, a, c),
            resample=Image.BICUBIC,
        )


__all__ = ["FairyEyeRenderer", "fault_clock"]
