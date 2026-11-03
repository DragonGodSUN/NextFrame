"""「Fairy 之眼」— a tkinter recreation of the Fairy mascot eye.

Reference implementation (Apache-2.0):
`Chengzhibense/Fairy-DSH · fairy-visual <https://github.com/Chengzhibense/Fairy-DSH>`_,
specifically ``dsh-fairy-visual/src/client/mascot-eye-svg.js``,
``mascot-style.js``, ``mascot-runtime.js`` and ``mascot-geometry.js``.

Static benchmark
----------------
``assets/fairy-eye/preview-reference.png`` is the upstream SVG rendered with
resvg; ``preview-vs-reference.png`` lines it up against this pack at the same
sizes. The geometry constants below come straight from ``mascot-geometry.js``
so the silhouette (disc / lashes / sclera / iris / highlight) matches.

What the reference draws
------------------------
A 160×160 SVG stage: a blue outer disc with a thin white rim and a *linear*
top-light gradient; four dark lashes (a dark circle union a rotated rounded
square) that rotate clockwise once every 15 s; a white sclera scaled to 90 %
with a soft radial halo; four eyeball layers that breathe from the inside out;
a lower-right highlight with its own radial halo; a quiet scanline texture; an
expanding lash-pulse ring; and two glitch modes (horizontal ``threads`` and
five displaced ``blocks``). Expressions are ``normal`` / ``thinking`` (the
upper lid pushes down) / ``comforting`` (a shallow, drooped brow), switched
with a two-burst glitch transition.

What maps to tkinter
--------------------
The launcher is a colour-key window, so there is no alpha channel (this Tk
build also ignores stipple entirely — verified by rendering). Everything soft
is therefore approximated with pre-blended colours, dashed strokes and
palette lifts:

* the disc's linear gradient is painted as horizontal chord bands;
* the sclera halo and highlight halo are stacks sampled from the SVG's
  radial-gradient stops, so they fade instead of banding;
* the reference's masked hairline halo is carried by dotted rings: opaque Tk
  pixels would turn the hairline field into a dotted grid;
* the pulse ring is capped to the halo band and drawn as a clipped dashed
  polyline, so it never emits out-of-bounds coordinates;
* threads / blocks are reproduced by redrawing the eyeball layers as
  horizontally displaced chords (Tk has no clip paths);
* the eye flicker is a one-frame palette lift rather than an alpha overlay.

State mapping: ``busy`` → thinking, hover → comforting, ``blinking`` → the
reference's eye-flicker flash, and the first 0.26 s after a state change plays
the reference's two-burst glitch transition (``ctx.state_age``).
Slow cycles read ``ctx.clock`` (free-running seconds); ``ctx.phase`` wraps too
early for a 15 s lash rotation.
"""

import math

from ..colors import blend
from .base import PackContext, box, circle_box, points, rotated

# ── Reference palette (fixed Fairy blue; deliberately not theme-derived) ────
_DISC_A = "#4053f0"      # disc gradient top
_DISC_MID = "#3045dc"    # disc gradient middle (offset .54)
_DISC_B = "#3d50c8"      # disc gradient bottom
_RIM = "#f2fbff"         # thin white rim
_LASH = "#2b3388"        # rotating lashes / eyelid
_SCLERA = "#eef0f5"      # white of the eye
_LAYER3 = "#9daee0"      # gray-blue outer iris
_IRIS = "#317bcf"        # blue iris
_PUPIL = "#3b3d8a"       # dark pupil
_WHITE = "#f5f8fd"       # highlight
_HALO = "#c9f8ff"        # scanline / pulse tint
_OUTER_HALO = "#c9efff"  # outer rim glow

# ── Reference geometry (viewBox 160 → normalized 0..1) ─────────────────────
_DISC_R = 0.425
_DISC_RIM_W = 0.0075
_LASH_R = 0.3234375
_LASH_HALF = 0.26875
_LASH_BEVEL = 0.0125     # the SVG's rect rx="2" ≈ 2/160
_SCLERA_R = 0.3
_SCLERA_HALO_R = 0.35
_EYE_SCALE = 0.90        # reference `.dsh-fairy-eye { transform: scale(.9) }`
_LAYER3_R = 0.20625
_LAYER2_R = 0.1509375
_IRIS_R = 0.146875
_PUPIL_R = 0.1
_HIGHLIGHT_X, _HIGHLIGHT_Y = 0.6125, 0.628125
_HIGHLIGHT_R = 0.06875
_HIGHLIGHT_HALO_R = 0.1125

# Radial-gradient stops from the SVG, as (radius fraction, alpha).
_SCLERA_HALO_STOPS = (
    (0.82, 0.0), (0.875, 0.28), (0.89, 0.19), (0.91, 0.11),
    (0.94, 0.07), (0.96, 0.035), (1.0, 0.0),
)
_HIGHLIGHT_HALO_STOPS = (
    (0.53, 0.0), (0.56, 0.16), (0.611, 0.43), (0.72, 0.19),
    (0.77, 0.12), (0.83, 0.055), (0.89, 0.02), (0.96, 0.004), (1.0, 0.0),
)

# ── Timing (seconds, straight from the reference) ──────────────────────────
_EYE_CYCLE = 1.44        # one full contract/expand breath
_LEAD = (0.0, 0.045, 0.090, 0.180)
_LASH_TURN = 15.0        # one clockwise rotation
_PULSE_CYCLE = 4.0
_FAULT_CYCLE_IDLE = 4.6
_FAULT_CYCLE_BUSY = 3.2
_FAULT_LENGTH = 0.42
_FAULT_PULSE = 0.042
_TRANSITION = 0.26       # reference two-burst transition length


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return low if value < low else high if value > high else value


def _lerp(from_: float, to: float, t: float) -> float:
    return from_ + (to - from_) * t


def _interp(stops: tuple, x: float) -> float:
    """Piecewise-linear lookup in a ``(x, value)`` stop list."""
    if x <= stops[0][0]:
        return stops[0][1]
    for (x0, v0), (x1, v1) in zip(stops, stops[1:]):
        if x <= x1:
            return _lerp(v0, v1, (x - x0) / (x1 - x0))
    return stops[-1][1]


def _rand(seed: float) -> float:
    """Deterministic 0..1 noise — a pack is stateless, so glitch indices seed it."""
    value = math.sin(seed * 12.9898 + 78.233) * 43758.5453
    return value - math.floor(value)


def _breathe(clock: float, lead: float = 0.0) -> float:
    """Eased 0→1→0 breath, matching the reference's 1.44 s ping-pong cycle."""
    cycle = ((clock + lead) / _EYE_CYCLE) % 1.0
    triangle = 1.0 - abs(2.0 * cycle - 1.0)
    return triangle * triangle * (3.0 - 2.0 * triangle)


def _chord(cy: float, r: float, y: float, cx: float = 0.5):
    """Normalized horizontal chord of a circle at ``y`` → ``(x0, x1)`` or None."""
    dy = y - cy
    if abs(dy) >= r:
        return None
    half = math.sqrt(r * r - dy * dy)
    return cx - half, cx + half


def _tint(colour: str, amount: float) -> str:
    """Lift a colour toward white (glitch flash / hover brightness)."""
    return blend(colour, "#ffffff", _clamp(amount, 0.0, 0.45))


def _oval(cv, s: int, cx: float, cy: float, r: float, *, scale: float,
          dx: float = 0.0, fill: str = "", outline: str = "",
          width: int = 1) -> None:
    cv.create_oval(
        *box(circle_box(cx, cy, r), s, scale=scale, dx=dx),
        fill=fill, outline=outline, width=width,
    )


def _line(cv, s: int, a: tuple, b: tuple, colour: str, width: int, *,
          scale: float, dx: float = 0.0,
          dash: tuple | None = None) -> None:
    kwargs: dict = {"fill": colour, "width": width}
    if dash:
        kwargs["dash"] = dash
    cv.create_line(*points((a, b), s, scale=scale, dx=dx), **kwargs)


def _ring(cv, s: int, cx: float, cy: float, r: float, colour: str, width: int,
          *, scale: float, dx: float = 0.0,
          dash: tuple | None = None) -> None:
    """Circle outline as a sampled polyline, clipped to the canvas.

    A polyline is used instead of ``create_oval`` because (a) Tk has no
    anti-aliasing either way, (b) large rings must not emit negative
    coordinates, and (c) the sprite gets translucent gaps only through
    ``dash`` (this Tk build ignores stipple).

    The sampled ring is split into in-bounds runs; a ring that has grown
    entirely outside the window draws nothing.
    """
    samples = max(64, min(160, int(r * s * 2)))
    runs: list[list[float]] = []
    run: list[float] = []
    for index in range(samples + 1):
        angle = 2.0 * math.pi * index / samples
        x = cx + r * math.cos(angle)
        y = cy + r * math.sin(angle)
        px = (0.5 + (x - 0.5) * scale) * s + dx
        py = (0.5 + (y - 0.5) * scale) * s
        if 0.0 <= px <= s and 0.0 <= py <= s:
            run.extend((px, py))
        elif run:
            if len(run) >= 4:
                runs.append(run)
            run = []
    if len(run) >= 4:
        runs.append(run)
    for run in runs:
        kwargs: dict = {"fill": colour, "width": width}
        if dash:
            kwargs["dash"] = dash
        cv.create_line(*run, **kwargs)


def _quad_point(t: float, control_y: float):
    """Reference lid curve: (20,60) → control (80, control_y) → (140,60)."""
    x = 20.0 + 120.0 * t
    y = ((1.0 - t) ** 2) * 60.0 + 2.0 * (1.0 - t) * t * control_y + (t ** 2) * 60.0
    return x, y


def _lid_polygon(state: str, progress: float) -> tuple[tuple[float, float], ...]:
    """The reference's eyelid clip, as a polygon inside the 51.75 lash circle.

    ``thinking`` pushes the upper lid down (a downward arc); ``comforting``
    draws a shallow, slightly drooped brow. The reference clips the whole eye
    group with this shape; Tk has no clip paths, so the same region is filled
    with the lash colour and merges into the rotating lashes.
    """
    if state == "thinking":
        ty, sy, control_y = 14.5 + progress, 0.55 + 0.45 * progress, 90.0
    else:
        ty, sy, control_y = -4.0 + 8.0 * progress, 1.0, 30.0

    def curve(t: float):
        x, y = _quad_point(t, control_y)
        return x, 60.0 + ty + (y - 60.0) * sy

    cx = cy = 80.0
    radius = 51.75

    def gap(t: float) -> float:
        x, y = curve(t)
        return math.hypot(x - cx, y - cy) - radius

    roots: list[float] = []
    previous_t, previous = 0.0, gap(0.0)
    for index in range(1, 97):
        t = index / 96.0
        current = gap(t)
        if previous == 0.0:
            roots.append(t)
        elif previous * current < 0.0:
            low, high = previous_t, t
            for _ in range(24):
                mid = (low + high) / 2.0
                if (gap(low) < 0.0) != (gap(mid) < 0.0):
                    high = mid
                else:
                    low = mid
            roots.append((low + high) / 2.0)
        previous_t, previous = t, current
    if len(roots) < 2:
        return ()  # lid entirely outside the lash circle: draw nothing

    start_t, end_t = roots[0], roots[-1]
    polygon: list[tuple[float, float]] = []
    samples = 22
    for index in range(samples + 1):
        t = start_t + (end_t - start_t) * index / samples
        x, y = curve(t)
        polygon.append((x / 160.0, y / 160.0))

    right_x, right_y = curve(end_t)
    left_x, left_y = curve(start_t)
    angle_start = math.degrees(math.atan2(right_y - cy, right_x - cx)) % 360.0
    angle_end = math.degrees(math.atan2(left_y - cy, left_x - cx)) % 360.0
    target = angle_end - 360.0 if angle_end > angle_start else angle_end
    arc_samples = 26
    for index in range(1, arc_samples):
        angle = angle_start + (target - angle_start) * index / arc_samples
        rad = math.radians(angle)
        polygon.append(
            ((cx + radius * math.cos(rad)) / 160.0,
             (cy + radius * math.sin(rad)) / 160.0)
        )
    return tuple(polygon)


class FairyEyePack:
    """Fairy's big eye: rotating lashes, breathing iris, pulse ring, glitches."""

    id = "fairy-eye"
    label = "Fairy 之眼"
    label_en = "Fairy Eye"
    # The disc (r=68 + stroke/2 = 68.6 of the 160 stage) is the click target;
    # the translucent halo / pulse around it stays click-through in RGBA mode.
    hit_radius = 68.6 / 160.0

    def render_rgba(self, ctx: PackContext, renderer):
        """True-alpha bridge (upgrade M2): state → the Pillow renderer.

        The Tk ``draw`` above stays as the fallback path; this mapping is the
        only thing the layered window needs from the pack.
        """
        return renderer.render(
            clock=ctx.clock, busy=ctx.busy, hover=ctx.hover,
            pressed=ctx.pressed, blinking=ctx.blinking,
            intensity=ctx.intensity, glitch=ctx.glitch,
            state_age=ctx.state_age,
        )

    def draw(self, ctx: PackContext) -> None:
        cv = ctx.canvas
        s = ctx.size
        clock = ctx.clock
        busy = ctx.busy

        scale = 1.0
        if ctx.pressed:
            scale = 0.965
        elif ctx.hover > 0.0:
            scale = 1.0 + 0.03 * ctx.hover
        scale = _clamp(scale, 0.95, 1.05)

        energy = _clamp(ctx.intensity, 0.4, 1.6)

        # ── fault scheduler: state transition bursts + periodic idle faults ─
        # ``ctx.glitch`` is the user's 「显示故障特效」 switch: breathing, lashes
        # and the pulse ring keep running, but no tearing at all.
        fault_mode = "threads"
        if not ctx.glitch:
            fault_active = False
            fault_pulse = 0
            jdx = 0.0
            flash = 0.0
        elif ctx.state_age < _TRANSITION:
            fault_active = True
            fault_pulse = int(ctx.state_age / (_TRANSITION / 8.0))
            # The reference runs a threads burst, then blocks, then threads.
            fault_mode = (
                "threads" if fault_pulse < 2
                else "blocks" if fault_pulse < 4
                else "threads"
            )
            jitter = (_rand(fault_pulse * 5.7 + 1.0) * 2.0 - 1.0) * 1.4
            jdx = jitter * 0.014 * s * energy
            flash = (0.05 + 0.06 * _rand(fault_pulse * 2.3)) * energy
        else:
            cycle_len = _FAULT_CYCLE_BUSY if busy else _FAULT_CYCLE_IDLE
            cycle_index = int(clock // cycle_len)
            in_cycle = clock - cycle_index * cycle_len
            fault_start = 1.9 + _rand(cycle_index * 3.7 + 1.0) * 1.7
            fault_active = fault_start <= in_cycle <= fault_start + _FAULT_LENGTH
            fault_pulse = (
                int((in_cycle - fault_start) / _FAULT_PULSE)
                if fault_active else 0
            )
            fault_mode = (
                "blocks" if (cycle_index + fault_pulse) % 2 else "threads"
            )
            if fault_active:
                jitter = (_rand(fault_pulse * 7.3 + cycle_index * 11.1) * 2.0 - 1.0)
                jdx = jitter * 0.012 * s * energy
                flash = (0.04 + 0.06 * _rand(fault_pulse * 3.1 + cycle_index)) * energy
            else:
                jdx = 0.0
                flash = 0.0
        jdx_eye = jdx if fault_mode == "blocks" else jdx * 0.7

        amount = 0.16 * ctx.hover + flash
        if ctx.pressed:
            amount = max(0.0, amount - 0.05)
        # The reference's eye flicker is a very short white wash over the disc;
        # without alpha, lift the whole palette slightly for the two blink frames.
        if ctx.blinking:
            amount += 0.12 * energy

        def tinted(colour: str) -> str:
            return _tint(colour, amount)

        # ── reference halo: dashed hairlines / dotted rings behind the disc ─
        self._outer_halo(cv, s, scale, tinted, clock)

        # ── pulse ring (behind the disc, exactly like the reference layer) ──
        self._pulse(cv, s, clock, scale)

        # ── blue disc: reference linear gradient as horizontal chord bands ──
        self._disc(cv, s, scale, tinted)
        _oval(
            cv, s, 0.5, 0.5, _DISC_R, scale=scale, outline=tinted(_RIM),
            width=max(1, round(s * _DISC_RIM_W)),
        )

        # ── rotating lashes: dark circle ∪ rounded rotated square ──────────
        lash_angle = (clock / _LASH_TURN) * 360.0 % 360.0
        lash_dx = -jdx * 0.35
        _oval(cv, s, 0.5, 0.5, _LASH_R, scale=scale, dx=lash_dx,
              fill=tinted(_LASH))
        cv.create_polygon(
            *points(self._lash_square(lash_angle), s, scale=scale, dx=lash_dx),
            fill=tinted(_LASH), outline="",
        )

        # ── scanline texture: on the disc/lashes, never across the eye ─────
        step = max(5.0 / s, 0.05)
        y = 0.5 - _DISC_R + step
        scan_colour = tinted(blend(_DISC_MID, _HALO, 0.05))
        while y < 0.5 + _DISC_R:
            span = _chord(0.5, _DISC_R * 0.985, y)
            if span:
                _line(
                    cv, s, (span[0], y), (span[1], y), scan_colour, 1,
                    scale=scale, dx=jdx,
                )
            y += step

        # ── breathing eye anatomy (reference `.dsh-fairy-eye { scale(.9) }`) ─
        breath_sclera = _lerp(0.985, 0.91, _breathe(clock, _LEAD[0]))
        breath_3 = _lerp(1.0, 0.90, _breathe(clock, _LEAD[1]))
        breath_2 = _lerp(1.0, 0.87, _breathe(clock, _LEAD[2]))
        breath_1 = _lerp(1.0, 0.85, _breathe(clock, _LEAD[3]))
        k_sclera = _EYE_SCALE * breath_sclera
        k3 = _EYE_SCALE * breath_3
        k2 = _EYE_SCALE * breath_2
        k1 = _EYE_SCALE * breath_1

        self._sclera_halo(cv, s, scale, jdx_eye, k_sclera, tinted)
        _oval(cv, s, 0.5, 0.5, _SCLERA_R * k_sclera, scale=scale, dx=jdx_eye,
              fill=tinted(_SCLERA))

        # eyeball layers, inside → outside breathing
        _oval(cv, s, 0.5, 0.5, _LAYER3_R * k3, scale=scale, dx=jdx_eye,
              fill=tinted(_LAYER3))
        _oval(cv, s, 0.5, 0.5, _LAYER2_R * k2, scale=scale, dx=jdx_eye,
              fill=tinted(_SCLERA))
        _oval(cv, s, 0.5, 0.5, _IRIS_R * k2, scale=scale, dx=jdx_eye,
              fill=tinted(_IRIS))
        _oval(cv, s, 0.5, 0.5, _PUPIL_R * k1, scale=scale, dx=jdx_eye,
              fill=tinted(_PUPIL))

        self._highlight(cv, s, scale, jdx_eye, k2, tinted)

        # ── expression: thinking lid (busy) / comforting brow (hover) ──────
        lid_state = ""
        lid_progress = 0.0
        if busy:
            lid_state, lid_progress = "thinking", _breathe(clock)
        elif ctx.hover > 0.02:
            lid_state, lid_progress = "comforting", _breathe(clock)
        if lid_state:
            polygon = _lid_polygon(lid_state, lid_progress)
            if polygon:
                cv.create_polygon(
                    *points(polygon, s, scale=scale, dx=jdx_eye),
                    fill=tinted(blend(_LASH, "#000000", 0.08)), outline="",
                )
                # The reference's scanline texture is painted above the lid too.
                self._lid_texture(
                    cv, s, scale, jdx_eye, lid_state, lid_progress, tinted,
                )

        # ── glitch: displaced horizontal slices of the eye ─────────────────
        if fault_active:
            self._fault(
                cv, s, fault_mode, fault_pulse, 0, jdx_eye, scale, tinted,
                (_SCLERA_R * k_sclera, _LAYER3_R * k3, _IRIS_R * k2,
                 _PUPIL_R * k1),
            )

        # ── hover aura: one extra dashed ring just outside the disc ────────
        if ctx.hover > 0.02:
            _ring(
                cv, s, 0.5, 0.5, 0.463 + 0.002 * math.sin(clock * 2.2),
                tinted(_OUTER_HALO), max(1, round(s * 0.004)),
                scale=scale, dash=(1, 2),
            )

    # ── helpers ─────────────────────────────────────────────────────────────

    def _lash_square(self, angle: float) -> tuple[tuple[float, float], ...]:
        """The reference's lash square (86×86, rx=2) as a beveled octagon."""
        h, b = _LASH_HALF, _LASH_BEVEL
        shape = (
            (0.5 - h + b, 0.5 - h), (0.5 + h - b, 0.5 - h),
            (0.5 + h, 0.5 - h + b), (0.5 + h, 0.5 + h - b),
            (0.5 + h - b, 0.5 + h), (0.5 - h + b, 0.5 + h),
            (0.5 - h, 0.5 + h - b), (0.5 - h, 0.5 - h + b),
        )
        return rotated(shape, (0.5, 0.5), angle)

    def _disc(self, cv, s: int, scale: float, tinted) -> None:
        """Paint the reference's linear gradient as horizontal chord bands."""
        steps = max(8, min(36, s // 5))
        band = 2.0 * _DISC_R / steps
        width = max(1, round(band * s) + 1)
        for index in range(steps):
            t = (index + 0.5) / steps
            y = 0.5 - _DISC_R + band * (index + 0.5)
            span = _chord(0.5, _DISC_R * 0.999, y)
            if not span:
                continue
            colour = (
                blend(_DISC_A, _DISC_MID, t / 0.54)
                if t <= 0.54
                else blend(_DISC_MID, _DISC_B, (t - 0.54) / 0.46)
            )
            _line(cv, s, (span[0], y), (span[1], y), tinted(colour), width,
                  scale=scale)

    def _sclera_halo(self, cv, s: int, scale: float, dx: float,
                     k_sclera: float, tinted) -> None:
        """The SVG's white radial halo, sampled into pre-blended rings."""
        rings = 14 if s >= 96 else 10 if s >= 56 else 4
        spacing = (_SCLERA_HALO_R * 0.18 * k_sclera / rings) * s
        for index in range(rings + 1):
            fraction = 0.82 + 0.18 * index / rings
            alpha = _interp(_SCLERA_HALO_STOPS, fraction)
            radius = _SCLERA_HALO_R * fraction * k_sclera
            _ring(
                cv, s, 0.5, 0.5, radius, tinted(blend(_LASH, _WHITE, alpha)),
                max(1, round(spacing * 1.8)), scale=scale, dx=dx,
            )

    def _highlight(self, cv, s: int, scale: float, dx: float, k2: float,
                   tinted) -> None:
        """Lower-right highlight with its radial halo, from the SVG stops.

        The glow sits mostly over the gray-blue layer and the white sclera, so
        the pre-blended stack stays close to ``_SCLERA``: that keeps it
        invisible on the sclera and reads as a soft lift on the iris/layer.
        """
        hx = 0.5 + (_HIGHLIGHT_X - 0.5) * k2
        hy = 0.5 + (_HIGHLIGHT_Y - 0.5) * k2
        rings = 10 if s >= 96 else 7 if s >= 56 else 3
        for index in range(rings):
            fraction = _lerp(1.0, 0.611, index / (rings - 1))
            alpha = _interp(_HIGHLIGHT_HALO_STOPS, fraction)
            colour = blend(_SCLERA, _WHITE, 0.05 + 0.40 * alpha)
            _oval(
                cv, s, hx, hy, _HIGHLIGHT_HALO_R * fraction * k2,
                scale=scale, dx=dx, fill=tinted(colour),
            )
        _oval(cv, s, hx, hy, _HIGHLIGHT_R * k2, scale=scale, dx=dx,
              fill=tinted(_WHITE))

    def _outer_halo(self, cv, s: int, scale: float, tinted, clock: float) -> None:
        """The reference's radial glow around the disc, as dotted rings.

        The reference paints it as a masked field of horizontal hairlines.
        Reproducing that with opaque Tk pixels turns it into a dotted grid, so
        the same glow is carried by three dashed rings instead: the dash gaps
        are real transparent holes in the colour-key window and the result
        stays clean at 56–128 px.
        """
        if s < 96:
            return  # at icon sizes the reference halo is all but invisible
        breathing = 0.0015 * math.sin(clock * 1.35)
        for radius, dash, mix in (
            (0.445, (2, 5), 0.85),
            (0.478, (2, 7), 0.92),
        ):
            _ring(
                cv, s, 0.5, 0.5, radius + breathing,
                tinted(blend(_OUTER_HALO, _DISC_MID, mix)),
                1, scale=scale, dash=dash,
            )

    def _pulse(self, cv, s: int, clock: float, scale: float) -> None:
        """Expanding lash-pulse ring: `.98 → 1.45` scale over the 4 s cycle.

        The reference grows to 2.78× from a much larger stage; at launcher
        size that would leave the window almost immediately, so the ring is
        capped just outside the disc rim and faded out with sparser dashes.
        """
        u = (clock % _PULSE_CYCLE) / _PULSE_CYCLE
        if s < 56 or u >= 0.27:
            return
        if u < 0.05:
            opacity = 0.72 * u / 0.05
        elif u < 0.12:
            opacity = _lerp(0.72, 0.52, (u - 0.05) / 0.07)
        elif u < 0.20:
            opacity = _lerp(0.52, 0.19, (u - 0.12) / 0.08)
        else:
            opacity = _lerp(0.19, 0.0, (u - 0.20) / 0.07)
        if opacity <= 0.03:
            return
        radius = 0.428 + 0.058 * min(u / 0.27, 1.0)
        if opacity > 0.40:
            dash = (2, 2)
        elif opacity > 0.12:
            dash = (2, 3)
        else:
            dash = (1, 4)
        width = max(1, round(s * 0.006))
        colour = blend(_HALO, _DISC_MID, 0.30)
        _ring(cv, s, 0.5, 0.5, radius, colour, width, scale=scale, dash=dash)
        _ring(cv, s, 0.5, 0.5, radius * 0.972, colour, max(1, width - 1),
              scale=scale, dash=dash)

    def _lid_texture(self, cv, s: int, scale: float, dx: float, state: str,
                     progress: float, tinted) -> None:
        """Scanlines over the closed lid, matching the reference's texture.

        The lid polygon is the region above the clip curve; for each scanline
        row the curve is solved for its x-range, then intersected with the lash
        circle. Called only for the two lid states.
        """
        if state == "thinking":
            ty, sy, control_y = 14.5 + progress, 0.55 + 0.45 * progress, 90.0
        else:
            ty, sy, control_y = -4.0 + 8.0 * progress, 1.0, 30.0
        a = 120.0 - 2.0 * control_y
        step = max(4.0 / s, 0.045)
        colour = tinted(blend(_LASH, _HALO, 0.07))
        y = 0.5 - _LASH_R + step
        while y < 0.5:
            # raw(t) = 60 + a·t(t-1); the lid is where raw is above this row.
            target = (y * 160.0 - 60.0 - ty) / sy
            discriminant = a * a + 4.0 * a * target
            if discriminant > 0.0:
                root = math.sqrt(discriminant)
                first = _clamp((a - root) / (2.0 * a))
                second = _clamp((a + root) / (2.0 * a))
                lo, hi = (first, second) if first < second else (second, first)
                # a < 0 (thinking): the lid is the middle interval; a > 0
                # (comforting brow) leaves the middle out and keeps the sides.
                intervals = ((lo, hi),) if a < 0 else ((0.0, lo), (hi, 1.0))
                span = _chord(0.5, _LASH_R, y)
                if span:
                    for start_t, end_t in intervals:
                        x0 = max((20.0 + 120.0 * start_t) / 160.0, span[0])
                        x1 = min((20.0 + 120.0 * end_t) / 160.0, span[1])
                        if x1 - x0 > 0.01:
                            _line(cv, s, (x0, y), (x1, y), colour, 1,
                                  scale=scale, dx=dx)
            y += step

    def _fault(self, cv, s: int, mode: str, pulse: int, cycle_index: int,
               jdx: float, scale: float, tinted, radii: tuple) -> None:
        """Displaced horizontal slices, mimicking the reference's fault modes.

        Tk has no clip paths, so the reference's five clipped ``<use>`` copies
        are approximated by redrawing the eyeball layers as horizontal chords
        with a per-slice x shift. At launcher size that is indistinguishable
        from a torn slice; the thread mode does the same with one-pixel lines.
        """
        seed = pulse * 7.3 + cycle_index * 11.1
        sclera_r, layer3_r, iris_r, pupil_r = radii
        layers = (
            (sclera_r, _SCLERA), (layer3_r, _LAYER3),
            (iris_r, _IRIS), (pupil_r, _PUPIL),
        )
        if mode == "blocks":
            for index in range(3):
                y = 0.5 + (_rand(seed + index * 2.7) - 0.5) * sclera_r * 1.5
                shift = (_rand(seed + index * 5.1) - 0.5) * 0.08
                shift *= -1.0 if index % 2 else 1.0
                for dy in (0.0, 1.5 / s):
                    for layer_r, colour in layers:
                        span = _chord(0.5, layer_r, y + dy)
                        if span:
                            _line(
                                cv, s, (span[0] + shift, y + dy),
                                (span[1] + shift, y + dy), tinted(colour),
                                max(1, round(s * 0.008)), scale=scale, dx=jdx,
                            )
        else:
            for index in range(4):
                y = 0.5 + (_rand(seed + index * 3.3) - 0.5) * sclera_r * 2.0
                shift = (_rand(seed + index * 1.9) - 0.5) * 0.035
                for layer_r, colour in (
                    (sclera_r, _SCLERA), (iris_r, _IRIS),
                ):
                    span = _chord(0.5, layer_r, y)
                    if span:
                        _line(
                            cv, s, (span[0] + shift, y),
                            (span[1] + shift, y), tinted(colour),
                            max(1, round(s * 0.006)), scale=scale, dx=jdx,
                        )
