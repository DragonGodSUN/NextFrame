"""Tests for the Fairy Eye Pillow RGBA renderer (upgrade M1).

The Tk pack's contract lives in ``test_attach_ball.py`` / ``test_fairy_eye_pack.py``;
this file covers the RGBA backend: canvas invariants at every preset size,
determinism (a stateless renderer must be reproducible), the state inputs and
the pure timing helpers.
"""

import math

import pytest

pytest.importorskip("PIL")

from attach.render.fairy_eye_rgba import (  # noqa: E402
    FairyEyeRenderer,
    _breath,
    _pulse_opacity,
    _pulse_scale,
    fault_clock,
)

PRESET_SIZES = (32, 40, 56, 72, 96, 128, 160, 192, 256)


def render(**kwargs):
    size = kwargs.pop("size", 96)
    kwargs.setdefault("clock", 0.42)
    return FairyEyeRenderer(size, supersample=2).render(**kwargs)


# ── canvas invariants ───────────────────────────────────────────────────────

@pytest.mark.parametrize("size", PRESET_SIZES)
def test_render_size_and_alpha_bounds(size):
    image = render(size=size, clock=0.42)
    assert image.size == (size, size)
    assert image.mode == "RGBA"
    alpha = image.getchannel("A")
    lo, hi = alpha.getextrema()
    assert 0 <= lo <= hi <= 255
    assert hi > 0  # the artwork is not empty


@pytest.mark.parametrize("size", PRESET_SIZES)
def test_disc_opaque_and_corners_transparent(size):
    image = render(size=size, clock=0.42)
    centre = image.getpixel((size // 2, size // 2))
    assert centre[3] >= 240          # pupil / disc fully opaque at the centre
    corner = image.getpixel((0, 0))
    assert corner[3] <= 30           # only the faint halo field reaches corners


def test_render_states_do_not_crash_all_sizes():
    for size in (32, 56, 256):
        for kwargs in (
            {"busy": True},
            {"hover": 1.0},
            {"pressed": True},
            {"blinking": True},
            {"state_age": 0.05},
            {"state_age": 0.15},
            {"glitch": False},
            {"intensity": 0.4},
            {"intensity": 1.6},
            {"clock": 13.7},
        ):
            image = render(size=size, **kwargs)
            assert image.size == (size, size)


def test_pad_extends_stage_within_same_canvas():
    """``pad`` widens the visible stage: output stays ``size`` px, the disc
    shrinks to ``size·160/(160+2·pad)`` px and the margin stays transparent
    (this is how M2 will fit the pulse ring inside a larger layered window)."""
    size, pad = 80, 20.0
    image = FairyEyeRenderer(size, supersample=2, pad=pad).render(clock=0.42)
    assert image.size == (size, size)
    assert image.getpixel((size // 2, size // 2))[3] >= 240
    # The SS canvas (N=size·2 over 200 stage units) is finally downscaled to
    # `size` px, so the disc spans (12+20)·0.8·0.5 ≈ 13 .. (148+20)·0.8·0.5 ≈ 67.
    xs = [x for x in range(size) if image.getpixel((x, size // 2))[3] >= 200]
    assert xs and 10 <= xs[0] <= 16 and 64 <= xs[-1] <= 70
    assert image.getpixel((1, 1))[3] <= 30


# ── determinism / statelessness ─────────────────────────────────────────────

def test_same_inputs_render_identical_frames():
    a = render(clock=3.231, state_age=0.15, intensity=1.3)
    b = render(clock=3.231, state_age=0.15, intensity=1.3)
    assert a.tobytes() == b.tobytes()


def test_clock_drives_lash_rotation():
    a = render(clock=0.0)
    b = render(clock=7.5)   # half a lash turn → different square corners
    assert a.tobytes() != b.tobytes()


def test_glitch_switch_changes_fault_frame():
    clock = fault_clock("blocks", 1)
    on = render(clock=clock)
    off = render(clock=clock, glitch=False)
    assert on.tobytes() != off.tobytes()


def test_state_age_plays_transition():
    idle = render(clock=0.42)
    burst1 = render(clock=0.42, state_age=0.05)      # threads burst
    burst2 = render(clock=0.42, state_age=0.15)      # blocks burst
    assert burst1.tobytes() != idle.tobytes()
    assert burst2.tobytes() != idle.tobytes()
    assert burst1.tobytes() != burst2.tobytes()


def test_lid_states_change_the_eye():
    idle = render(clock=0.42)
    thinking = render(clock=0.42, busy=True)
    comforting = render(clock=0.42, hover=1.0)
    assert thinking.tobytes() != idle.tobytes()
    assert comforting.tobytes() != idle.tobytes()


def test_blink_wash_brightens_the_disc():
    idle = render(clock=0.42)
    blink = render(clock=0.42, blinking=True)
    assert blink.tobytes() != idle.tobytes()
    # The flicker is a translucent white circle: the disc centre gets lighter.
    assert sum(blink.getpixel((80, 40))[:3]) > sum(idle.getpixel((80, 40))[:3])
    # Regression (M4): the wash must *composite* — a direct fill used to
    # replace the disc's alpha 255 with the wash's ~9 and hollow the icon out.
    assert blink.getpixel((80, 40))[3] == 255
    assert blink.getpixel((48, 48))[3] >= 240


def test_hover_zoom_keeps_canvas_size():
    image = render(size=96, clock=0.42, hover=1.0)
    assert image.size == (96, 96)
    pressed = render(size=96, clock=0.42, pressed=True)
    assert pressed.size == (96, 96)


# ── pure timing helpers ─────────────────────────────────────────────────────

def test_pulse_opacity_keyframes():
    assert _pulse_opacity(0.0) == pytest.approx(0.0, abs=1e-6)
    assert _pulse_opacity(0.05) == pytest.approx(0.72, abs=0.02)
    assert _pulse_opacity(0.12) == pytest.approx(0.52, abs=0.02)
    assert _pulse_opacity(0.20) == pytest.approx(0.19, abs=0.02)
    assert _pulse_opacity(0.27) == pytest.approx(0.0, abs=1e-6)
    assert _pulse_opacity(0.5) == 0.0


def test_pulse_scale_range():
    assert _pulse_scale(0.0) == pytest.approx(0.98, abs=1e-6)
    assert _pulse_scale(0.36) == pytest.approx(2.78, abs=1e-6)
    assert _pulse_scale(0.9) == 2.78
    # Halfway through the 36 % expansion the bezier is already ~75 % done.
    assert _pulse_scale(0.18) == pytest.approx(2.35, abs=0.15)


def test_breath_ping_pong_bounds():
    assert _breath(0.0) == pytest.approx(0.0, abs=1e-6)
    assert _breath(0.72) == pytest.approx(1.0, abs=1e-6)   # half cycle peak
    assert _breath(1.44) == pytest.approx(0.0, abs=1e-6)
    # The bezier easing keeps the ramp inside 0..1 everywhere.
    for step in range(50):
        value = _breath(1.44 * step / 50.0)
        assert 0.0 <= value <= 1.0


def test_fault_clock_finds_requested_mode():
    for mode in ("threads", "blocks"):
        clock = fault_clock(mode, 0)
        renderer = FairyEyeRenderer(64, supersample=1)
        active, found, _pulse, _cycle = renderer._schedule(clock, False, True, 999.0)
        assert active and found == mode


def test_steady_fault_gaps_within_upstream_band():
    """Fault re-arms land every 2.3–4.6 s (the reference's random window)."""
    from attach.render.fairy_eye_rgba import _steady_fault

    step = 0.02
    starts: list[float] = []
    modes: set[str] = set()
    previous_active = False
    for index in range(int(90.0 / step)):
        clock = index * step
        active, mode, _pulse, _cycle = _steady_fault(clock)
        if active and not previous_active:
            starts.append(clock)
            modes.add(mode)
        previous_active = active
    assert len(starts) >= 10                       # faults keep happening
    assert modes == {"threads", "blocks"}          # both modes still occur
    for a, b in zip(starts, starts[1:]):
        assert 2.2 <= b - a <= 4.8                 # gap band ≈ upstream 2.3–4.6


def test_halo_glow_is_radially_smooth():
    """The background glow must have no line texture (user feedback 0.3.8).

    The upstream hairline streaks read as broken dashed lines on a dark
    desktop; the renderer now paints a smooth radial fade, so every point at
    the same radius has the same alpha.
    """
    renderer = FairyEyeRenderer(96, supersample=2)
    halo = renderer._halo
    assert halo is not None
    import math as _math

    width = halo.width
    # Stage r=72: just outside the disc (68), well inside the canvas (80).
    radius_px = 72.0 * (width / 160.0)
    pixels = halo.load()
    samples = []
    for angle in (0, 45, 90, 135, 200, 315):
        x = int(width / 2 + radius_px * _math.cos(_math.radians(angle)))
        y = int(width / 2 + radius_px * _math.sin(_math.radians(angle)))
        samples.append(pixels[x, y][3])
    assert max(samples) - min(samples) <= 10     # a line field would vary by 100+
    assert samples[0] > 60                       # the glow is actually visible


def test_glow_scales_the_background_glow():
    """attach_ball_glow: 0 = no glow, 2 = brighter, default = unchanged."""
    # clock 3.0 s keeps the pulse ring out of the picture: the knob only
    # owns the two STATIC glow layers (background field + rim ring).
    clock = 3.0
    off = FairyEyeRenderer(96, supersample=2, glow=0.0).render(clock=clock)
    assert off.getpixel((2, 48))[3] == 0            # background band empty
    assert off.getpixel((80, 2))[3] == 0            # rim glow outside disc gone
    # The eye itself is untouched by the knob.
    assert off.getpixel((48, 48))[3] >= 240

    base = FairyEyeRenderer(96, supersample=2, glow=1.0).render(clock=clock)
    bright = FairyEyeRenderer(96, supersample=2, glow=2.0).render(clock=clock)
    px_base = base.getpixel((2, 48))[3]
    px_bright = bright.getpixel((2, 48))[3]
    assert px_bright > px_base > 0

    # Default constructor == explicit 1.0 (existing look is the default).
    plain = FairyEyeRenderer(96, supersample=2).render(clock=clock)
    assert plain.tobytes() == base.tobytes()


def test_pulse_ring_never_pokes_past_the_window():
    """The expanding pulse must stay inside the window (user feedback 0.3.8:
    a clipped ring read as broken arcs — parts of the outer ring vanished)."""
    renderer = FairyEyeRenderer(96, supersample=2, pad=40.0)   # window half = 120 units
    # u=0.24: the uncapped bezier scale (~2.4×) would push the ring past the
    # edge; the cap holds it inside and the opacity keyframes dissolve it.
    ring = renderer._pulse_layer(0.24 * 4.0)
    assert ring is not None
    bbox = ring.getbbox()
    assert bbox is not None
    assert 0 <= bbox[0] and bbox[2] <= ring.width
    assert 0 <= bbox[1] and bbox[3] <= ring.height
    # And the cap math itself: the largest scale keeps r+2 units inside.
    cap = (80.0 + renderer.pad - 4.0) / 52.0
    assert _pulse_scale(0.24) > cap                     # uncapped would clip
    assert min(_pulse_scale(0.24), cap) == cap


def test_threads_burst_does_not_wipe_the_canvas():
    """Regression (user video): with pad>0 the MESH grid was sized from the
    bare 160 stage and only covered its left ~two-thirds — the icon's right
    and bottom went transparent during every threads burst. The grid must
    span the whole padded canvas, so a burst may tear pixels but may not
    erase regions outright."""
    renderer = FairyEyeRenderer(192, supersample=2, pad=40.0)
    clock = fault_clock("threads", 1)
    idle = renderer.render(clock=clock, glitch=False)
    torn = renderer.render(clock=clock)
    opaque = lambda im: sum(1 for p in im.getdata() if p[3] > 200)  # noqa: E731
    assert opaque(torn) > opaque(idle) * 0.9


def test_small_sizes_drop_decorative_layers():
    """32–40 px balls skip halo field / pulse / scanlines (D-route tier)."""
    tiny = FairyEyeRenderer(48, supersample=2, pad=40.0)   # stage ≈ 32 px
    assert tiny._tiny and tiny._small
    assert tiny._halo is None and tiny._scanlines is None
    assert tiny._pulse_layer(0.2) is None
    image = tiny.render(clock=0.2)
    assert image.size == (48, 48)
    assert image.getpixel((24, 24))[3] >= 240           # eye still painted

    mid = FairyEyeRenderer(80, supersample=2)           # stage 80 px: field only
    assert not mid._tiny and not mid._small
    assert mid._halo is not None

    small = FairyEyeRenderer(48, supersample=2)         # stage 48 px: no pulse
    assert small._small and not small._tiny
    assert small._pulse_layer(0.2) is None
    big = FairyEyeRenderer(96, supersample=2)
    assert not big._small
    assert big._pulse_layer(0.2) is not None            # u = 0.05 → mid pulse
