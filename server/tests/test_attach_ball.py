"""Tests for the launcher's pure geometry, the animation-pack contract and
the card's remembered geometry.

The tkinter widget tree needs a display, so the packs are exercised against a
fake canvas that records every drawing call. That is the standardized contract
test: any pack added later must paint without raising and stay inside the
canvas at every supported size, theme and interaction state.
"""

import json
from pathlib import Path

import pytest

import attach.overlay as overlay
from attach.colors import TRANSPARENT_KEY
from attach.overlay import _blend, _clamp_into_bounds, _clamp_rect
from attach.packs import (
    DEFAULT_PACK_ID,
    PackContext,
    available,
    get_pack,
    pack_ids,
    resolve,
)
from attach.packs.base import (
    box,
    circle_box,
    diamond,
    points,
    rotate_about,
    rotated,
    tones,
)

# A single 1920×1080 primary screen.
_P = (0, 0, 1920, 1080)

PALETTES = {
    "dark": {
        "bg": "#181825", "surface": "#1e1e2e", "border": "#313244",
        "chip_bg": "#313244", "divider": "#313244", "text": "#cdd6f4",
        "dim": "#9399b2", "faint": "#6c7086", "accent": "#89b4fa",
        "error": "#f38ba8", "ok": "#a6e3a1",
    },
    "light": {
        "bg": "#e6e9ef", "surface": "#eff1f5", "border": "#bcc0cc",
        "chip_bg": "#ccd0da", "divider": "#bcc0cc", "text": "#4c4f69",
        "dim": "#7c7f93", "faint": "#9ca0b0", "accent": "#1e66f5",
        "error": "#d20f39", "ok": "#40a02b",
    },
}


class TestClampIntoBounds:
    def test_inside_bounds_untouched(self) -> None:
        assert _clamp_into_bounds(500, 300, 44, *_P) == (500, 300)

    def test_negative_pinned_to_origin(self) -> None:
        assert _clamp_into_bounds(-10, -99, 44, *_P) == (0, 0)

    def test_beyond_right_bottom_clamped(self) -> None:
        x, y = _clamp_into_bounds(5000, 4000, 44, *_P)
        assert x == 1920 - 44
        assert y == 1080 - 44

    def test_secondary_monitor_left_of_primary(self) -> None:
        # Virtual screen starting at x=-1920: a ball parked on that monitor
        # must not be dragged back to the primary screen's origin.
        virtual = (-1920, 0, 3840, 1080)
        assert _clamp_into_bounds(-1500, 300, 44, *virtual) == (-1500, 300)

    def test_off_the_virtual_left_edge_clamped_to_its_origin(self) -> None:
        virtual = (-1920, 0, 3840, 1080)
        assert _clamp_into_bounds(-5000, 300, 44, *virtual)[0] == -1920

    def test_screen_smaller_than_ball_pins_to_origin(self) -> None:
        assert _clamp_into_bounds(50, 50, 88, 0, 0, 40, 40) == (0, 0)


class TestClampRect:
    def test_width_and_height_are_clamped_independently(self) -> None:
        # A wide, short card near the bottom-right corner: each axis is
        # clamped by its own size, not by a shared square.
        assert _clamp_rect(1700, 900, 600, 300, 0, 0, 1920, 1080) == (1320, 780)

    def test_screen_smaller_than_the_rect_pins_to_origin(self) -> None:
        assert _clamp_rect(50, 50, 600, 300, 0, 0, 400, 200) == (0, 0)

    def test_secondary_monitor_negative_origin(self) -> None:
        assert _clamp_rect(-1800, 100, 600, 300, -1920, 0, 3840, 1080) == (-1800, 100)


class TestBlend:
    def test_endpoints_are_identity(self) -> None:
        assert _blend("#89b4fa", "#1e1e2e", 0.0) == "#89b4fa"
        assert _blend("#89b4fa", "#1e1e2e", 1.0) == "#1e1e2e"

    def test_midpoint(self) -> None:
        assert _blend("#000000", "#ffffff", 0.5) == "#808080"

    def test_out_of_range_t_extrapolates_then_clamps_channels(self) -> None:
        # Channels clamp to [0, 255], t itself is not clamped.
        assert _blend("#101010", "#f0f0f0", 2.0) == "#ffffff"
        assert _blend("#101010", "#f0f0f0", -1.0) == "#000000"

    def test_output_is_valid_hex_and_never_the_transparent_key(self) -> None:
        # Sweep blends across the palette the launcher actually paints with;
        # a colour equal to the transparent key would punch a hole in it.
        palette = ("#181825", "#1e1e2e", "#89b4fa", "#eff1f5", "#1e66f5",
                   "#ffffff", "#000000", "#313244")
        for a in palette:
            for b in palette:
                for t in (0.05, 0.16, 0.45, 0.5, 0.9, 0.95):
                    out = _blend(a, b, t)
                    assert len(out) == 7 and out[0] == "#"
                    int(out[1:], 16)  # parses
                    assert out != TRANSPARENT_KEY, (a, b, t)


class TestGeometryHelpers:
    def test_points_scale_shift_and_origin(self) -> None:
        assert points(((0.0, 0.0), (1.0, 1.0)), 10) == [0.0, 0.0, 10.0, 10.0]
        assert points(((0.0, 0.0),), 10, dx=1.0, dy=2.0) == [1.0, 2.0]
        # Scaling happens around the origin, then the offset is applied.
        assert points(((0.4, 0.4),), 100, scale=2.0) == pytest.approx([30.0, 30.0])

    def test_box_and_circle_box(self) -> None:
        assert box((0.0, 0.0, 1.0, 0.5), 10) == (0.0, 0.0, 10.0, 5.0)
        assert circle_box(0.5, 0.5, 0.25) == (0.25, 0.25, 0.75, 0.75)

    def test_rotate_about(self) -> None:
        # Canvas y grows downwards, so +90° turns (1, 0) into (0, 1).
        assert rotate_about(1.0, 0.0, 0.0, 0.0, 90.0) == pytest.approx((0.0, 1.0))
        assert rotate_about(2.0, 3.0, 2.0, 3.0, 45.0) == pytest.approx((2.0, 3.0))
        turned = rotated(((1.0, 0.0),), (0.0, 0.0), -90.0)[0]
        assert turned == pytest.approx((0.0, -1.0))

    def test_diamond(self) -> None:
        assert diamond(0.5, 0.5, 0.1) == (
            (0.5, 0.4), (0.6, 0.5), (0.5, 0.6), (0.4, 0.5),
        )

    def test_tones_are_one_hue_ramp_and_avoid_the_transparent_key(self) -> None:
        for palette in PALETTES.values():
            ramp = tones(palette)
            colours = (
                ramp.accent, ramp.surface, ramp.bg, ramp.base, ramp.deep,
                ramp.rim, ramp.light, ramp.pale, ramp.glow,
            )
            for colour in colours:
                assert len(colour) == 7 and colour[0] == "#"
                int(colour[1:], 16)
                assert colour != TRANSPARENT_KEY
            # The ramp must actually differentiate, or the artwork goes flat.
            assert len(set(colours)) >= 6
            # Hover brightens, press darkens.
            assert tones(palette, hover=1.0).base != ramp.base
            assert tones(palette, pressed=True).base != ramp.base


class FakeCanvas:
    """Records tkinter canvas calls instead of painting."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []

    def delete(self, *args, **kwargs) -> None:
        self.calls.append(("delete", args, kwargs))

    def __getattr__(self, name):  # create_oval / create_polygon / …
        def record(*args, **kwargs):
            self.calls.append((name, args, kwargs))
        return record

    def numeric_coords(self):
        for name, args, _kwargs in self.calls:
            for value in args:
                if isinstance(value, (int, float)):
                    yield name, value


class TestPackRegistry:
    def test_default_pack_is_registered(self) -> None:
        assert DEFAULT_PACK_ID in pack_ids()
        assert get_pack(DEFAULT_PACK_ID).id == DEFAULT_PACK_ID

    def test_unknown_pack_falls_back_to_the_default(self) -> None:
        assert get_pack("does-not-exist").id == DEFAULT_PACK_ID
        assert get_pack(None).id == DEFAULT_PACK_ID
        assert resolve("does-not-exist") == DEFAULT_PACK_ID

    def test_available_metadata_is_complete_and_unique(self) -> None:
        infos = available()
        assert infos
        ids = [info.id for info in infos]
        assert len(ids) == len(set(ids))
        assert DEFAULT_PACK_ID in ids
        for info in infos:
            assert info.id and info.label and info.label_en
            assert get_pack(info.id).id == info.id
            assert get_pack(info.id).label == info.label

    def test_a_second_pack_is_registered_for_swapping(self) -> None:
        # The interface is only proven if more than one pack exists.
        assert len(pack_ids()) >= 2

    def test_fairy_pack_is_registered(self) -> None:
        assert "fairy" in pack_ids()
        pack = get_pack("fairy")
        assert pack.label and pack.label_en
        assert pack.id == "fairy"


class TestBallSizeRange:
    """The diameter range is shared by config validation, the wheel/menu
    presets and the web sliders."""

    def test_expanded_range_and_presets_agree(self) -> None:
        assert overlay._BALL_MIN_SIZE == 32
        assert overlay._BALL_MAX_SIZE == 256
        assert overlay._BALL_SIZE in overlay._BALL_PRESETS
        for size in overlay._BALL_PRESETS:
            assert overlay._BALL_MIN_SIZE <= size <= overlay._BALL_MAX_SIZE
        assert set(overlay._Ball._BALL_SIZE_LABELS) == set(overlay._BALL_PRESETS)

    def test_presets_are_strictly_increasing(self) -> None:
        presets = overlay._BALL_PRESETS
        assert list(presets) == sorted(presets)
        assert len(set(presets)) == len(presets)


class TestPackContract:
    """Every registered pack must honour the drawing contract."""

    SIZES = (32, 44, 56, 72, 96, 128, 160, 256)
    PHASES = (0.0, 1.1, 3.0, 4.7, 6.1)

    @pytest.mark.parametrize("pack_id", pack_ids())
    def test_pack_paints_inside_the_canvas(self, pack_id: str) -> None:
        pack = get_pack(pack_id)
        for size in self.SIZES:
            for theme, palette in PALETTES.items():
                for phase in self.PHASES:
                    for busy in (False, True):
                        for hover in (0.0, 1.0):
                            for pressed in (False, True):
                                for blinking in (False, True):
                                    canvas = FakeCanvas()
                                    pack.draw(PackContext(
                                        canvas=canvas, size=size,
                                        palette=palette, theme=theme,
                                        phase=phase, busy=busy, hover=hover,
                                        pressed=pressed, blinking=blinking,
                                    ))
                                    coords = list(canvas.numeric_coords())
                                    assert len(coords) >= 8, (
                                        pack_id, size, theme, busy,
                                    )
                                    for name, value in coords:
                                        assert 0.0 <= value <= size, (
                                            pack_id, size, theme, phase,
                                            busy, hover, pressed, blinking,
                                            name, value,
                                        )

    @pytest.mark.parametrize("pack_id", pack_ids())
    def test_pack_does_not_clear_the_canvas(self, pack_id: str) -> None:
        # The overlay owns clearing, so a pack can be composited/rendered more
        # than once per frame if a future pack wants that.
        canvas = FakeCanvas()
        get_pack(pack_id).draw(PackContext(
            canvas=canvas, size=72, palette=PALETTES["dark"], theme="dark",
            phase=0.5, busy=False, hover=0.0, pressed=False, blinking=False,
        ))
        assert not any(name == "delete" for name, _args, _kw in canvas.calls)

    @pytest.mark.parametrize("pack_id", pack_ids())
    def test_pack_reacts_to_busy_and_hover(self, pack_id: str) -> None:
        pack = get_pack(pack_id)

        def paint(**state) -> int:
            canvas = FakeCanvas()
            context = dict(
                canvas=canvas, size=72, palette=PALETTES["dark"], theme="dark",
                phase=1.2, busy=False, hover=0.0, pressed=False, blinking=False,
            )
            context.update(state)
            pack.draw(PackContext(**context))
            return len(canvas.calls)

        assert paint(busy=True) != paint(busy=False)
        # Hover adds the halo rings.
        assert paint(hover=1.0) > paint(hover=0.0)


class TestCardState:
    """The card remembers where it was dragged and how big it was resized."""

    @pytest.fixture
    def state_file(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        f = tmp_path / "attach_card.json"
        monkeypatch.setattr(overlay, "_card_state_file", lambda: f)
        return f

    def test_roundtrip(self, state_file: Path) -> None:
        overlay._save_card_state(120, 80, 520, 300)

        assert overlay._load_card_state() == {"x": 120, "y": 80, "w": 520, "h": 300}

    def test_missing_file_means_no_memory(self, state_file: Path) -> None:
        assert overlay._load_card_state() is None

    def test_corrupt_file_falls_back_to_natural_size(self, state_file: Path) -> None:
        state_file.write_text("{not json", encoding="utf-8")

        assert overlay._load_card_state() is None

    def test_missing_keys_fall_back(self, state_file: Path) -> None:
        state_file.write_text(json.dumps({"x": 1, "y": 2}), encoding="utf-8")

        assert overlay._load_card_state() is None

    def test_tiny_saved_size_is_raised_to_the_minimum(self, state_file: Path) -> None:
        state_file.write_text(
            json.dumps({"x": 1, "y": 2, "w": 10, "h": 10}), encoding="utf-8"
        )

        state = overlay._load_card_state()

        assert state is not None
        assert state["w"] == overlay._CARD_MIN_W
        assert state["h"] == overlay._CARD_MIN_H
