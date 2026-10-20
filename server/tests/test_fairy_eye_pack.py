"""Tests for the Fairy Eye animation pack.

The generic drawing contract (bounds at every size/state) lives in
``test_attach_ball.py``; this file covers what makes this pack unique: the
reference's state mapping, the slow clock-driven cycles and the palette rules.
"""

import pytest

from attach.colors import TRANSPARENT_KEY
from attach.packs import PackContext, get_pack, pack_ids
from attach.packs.fairy_eye import FairyEyePack, _lid_polygon

PALETTE = {
    "bg": "#181825", "surface": "#1e1e2e", "border": "#313244",
    "chip_bg": "#313244", "divider": "#313244", "text": "#cdd6f4",
    "dim": "#9399b2", "faint": "#6c7086", "accent": "#89b4fa",
    "error": "#f38ba8", "ok": "#a6e3a1",
}


class FakeCanvas:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []

    def delete(self, *args, **kwargs) -> None:
        self.calls.append(("delete", args, kwargs))

    def __getattr__(self, name):
        def record(*args, **kwargs):
            self.calls.append((name, args, kwargs))
        return record

    def polygons(self) -> list[tuple]:
        return [args for name, args, _ in self.calls if name == "create_polygon"]

    def colours(self):
        for _name, _args, kwargs in self.calls:
            for value in kwargs.values():
                if isinstance(value, str) and value.startswith("#"):
                    yield value


def draw(pack: FairyEyePack, *, clock: float = 0.0, size: int = 96, **state):
    canvas = FakeCanvas()
    context = dict(
        canvas=canvas, size=size, palette=PALETTE, theme="dark",
        phase=clock * 2.1667 % 6.2832, busy=False, hover=0.0,
        pressed=False, blinking=False, clock=clock,
    )
    context.update(state)
    pack.draw(PackContext(**context))
    return canvas


class TestRegistration:
    def test_pack_is_registered(self) -> None:
        assert "fairy-eye" in pack_ids()
        pack = get_pack("fairy-eye")
        assert isinstance(pack, FairyEyePack)
        assert pack.label and pack.label_en


class TestClockAnimation:
    def test_lashes_rotate_with_the_clock(self) -> None:
        first = draw(FairyEyePack(), clock=0.0).polygons()
        second = draw(FairyEyePack(), clock=5.0).polygons()
        assert first and second
        # The 4-point lash square is the first polygon of every frame.
        assert first[0][:8] != second[0][:8]

    def test_pack_is_stateless_for_one_clock_value(self) -> None:
        pack = FairyEyePack()
        first = draw(pack, clock=1.7).calls
        second = draw(pack, clock=1.7).calls
        assert first == second

    def test_clock_defaults_to_zero_on_the_context(self) -> None:
        context = PackContext(
            canvas=FakeCanvas(), size=72, palette=PALETTE, theme="dark",
            phase=0.0, busy=False, hover=0.0, pressed=False, blinking=False,
        )
        assert context.clock == 0.0
        assert context.state_age >= 1.0
        assert context.intensity == 1.0
        assert context.glitch is True


class TestStateTransition:
    def test_state_change_plays_a_fault_burst(self) -> None:
        quiet = draw(FairyEyePack(), clock=1.0, state_age=5.0)
        transition = draw(FairyEyePack(), clock=1.0, state_age=0.06)
        assert len(transition.calls) > len(quiet.calls)

    def test_transition_ends_after_the_reference_window(self) -> None:
        settled = draw(FairyEyePack(), clock=1.0, state_age=0.40)
        fresh = draw(FairyEyePack(), clock=1.0, state_age=0.02)
        assert len(fresh.calls) > len(settled.calls)


class TestGlitchAndIntensity:
    def test_glitch_off_disables_periodic_faults(self) -> None:
        # clock 3.2 s falls inside the idle fault burst.
        gitching = draw(FairyEyePack(), clock=3.2)
        calm = draw(FairyEyePack(), clock=3.2, glitch=False)
        assert len(calm.calls) < len(gitching.calls)

    def test_glitch_off_disables_transition_bursts(self) -> None:
        settled = draw(FairyEyePack(), clock=1.0, state_age=5.0, glitch=False)
        fresh = draw(FairyEyePack(), clock=1.0, state_age=0.02, glitch=False)
        assert len(fresh.calls) == len(settled.calls)

    def test_intensity_scales_the_fault_amplitude(self) -> None:
        low = draw(FairyEyePack(), clock=3.2, intensity=0.4)
        high = draw(FairyEyePack(), clock=3.2, intensity=1.6)
        # Same frame, different brightness/jitter: the rendered calls differ.
        assert low.calls != high.calls

    def test_glitch_off_keeps_the_idle_eye_running(self) -> None:
        canvas = draw(FairyEyePack(), clock=1.0, glitch=False)
        assert len(canvas.calls) > 20  # disc, lashes, sclera, iris, scanlines…


class TestExpressions:
    def test_busy_draws_the_thinking_lid(self) -> None:
        idle = draw(FairyEyePack(), clock=0.4)
        thinking = draw(FairyEyePack(), clock=0.4, busy=True)
        assert len(thinking.polygons()) > len(idle.polygons())
        # The lid polygon is a long sampled curve; the lash square only has 4 points.
        assert max(len(args) for args in thinking.polygons()) > 40

    def test_hover_draws_the_comforting_lid(self) -> None:
        idle = draw(FairyEyePack(), clock=0.4)
        comforting = draw(FairyEyePack(), clock=0.4, hover=1.0)
        assert len(comforting.polygons()) > len(idle.polygons())
        assert max(len(args) for args in comforting.polygons()) > 40

    def test_thinking_adds_the_upper_lid_glitch_state(self) -> None:
        # A fault burst is due around clock 3.2 s in the idle schedule; busy uses
        # a shorter cycle, so at least one of the two frames must differ.
        assert draw(FairyEyePack(), clock=3.2).calls != draw(
            FairyEyePack(), clock=3.2, busy=True
        ).calls

    @pytest.mark.parametrize("state", ["thinking", "comforting"])
    @pytest.mark.parametrize("progress", [0.0, 0.5, 1.0])
    def test_lid_polygon_stays_inside_the_canvas(self, state: str,
                                                 progress: float) -> None:
        polygon = _lid_polygon(state, progress)
        assert len(polygon) > 8
        for x, y in polygon:
            assert 0.0 <= x <= 1.0
            assert 0.0 <= y <= 1.0


class TestPalette:
    def test_colours_are_hex_and_never_the_transparent_key(self) -> None:
        for clock in (0.0, 1.1, 2.4, 3.2, 4.9):
            canvas = draw(FairyEyePack(), clock=clock, busy=clock > 2,
                          hover=1.0 if clock > 4 else 0.0)
            for colour in canvas.colours():
                assert len(colour) == 7
                int(colour[1:], 16)
                assert colour != TRANSPARENT_KEY

    def test_pack_never_clears_the_canvas(self) -> None:
        canvas = draw(FairyEyePack(), clock=2.0)
        assert not any(name == "delete" for name, _args, _kwargs in canvas.calls)


class TestPulseAndHalo:
    def test_pulse_is_drawn_while_the_window_is_open(self) -> None:
        # u = 0.05..0.12 of the 4 s cycle carries the brightest ring.
        canvas = draw(FairyEyePack(), clock=0.32)
        dashed = [
            kwargs for name, _args, kwargs in canvas.calls
            if name == "create_line" and kwargs.get("dash")
        ]
        assert dashed

    def test_small_icons_skip_the_decorative_rings(self) -> None:
        small = draw(FairyEyePack(), clock=0.32, size=44)
        large = draw(FairyEyePack(), clock=0.32, size=96)
        assert len(large.calls) > len(small.calls)
