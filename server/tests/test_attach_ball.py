"""Tests for the floating ball's pure geometry helpers.

The tkinter widget tree needs a display, so only the pure math is unit tested
here: keeping the ball/card on screen across monitors, the fish icon's
normalized outline at every supported diameter, and the card's remembered
geometry.
"""

import json
import math
from pathlib import Path

import pytest

import attach.overlay as overlay
from attach.overlay import (
    _FISH_BODY,
    _FISH_DORSAL,
    _FISH_EYE_BOX,
    _FISH_MOUTH,
    _FISH_PECTORAL,
    _FISH_TAIL_PIVOT,
    _FISH_VENTRAL,
    _blend,
    _clamp_into_bounds,
    _clamp_rect,
    _fish_bubble_positions,
    _fish_box,
    _fish_points,
    _fish_tail_points,
    _rotate_about,
)

# A single 1920×1080 primary screen.
_P = (0, 0, 1920, 1080)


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


class TestFishGeometry:
    """The 大肥鱼 launcher is painted from normalized data; these tests keep
    that data on-canvas at every supported diameter and keep the tail wag and
    bubbles animating in a sane range."""

    SIZES = (28, 32, 44, 56, 88)

    def test_body_and_fins_stay_inside_the_canvas(self) -> None:
        for size in self.SIZES:
            for shape in (_FISH_BODY, _FISH_DORSAL, _FISH_PECTORAL, _FISH_VENTRAL):
                coords = _fish_points(shape, size)
                assert len(coords) % 2 == 0
                xs, ys = coords[0::2], coords[1::2]
                assert all(0 <= x <= size for x in xs), (size, shape)
                assert all(0 <= y <= size for y in ys), (size, shape)

    def test_eye_and_mouth_stay_on_the_head(self) -> None:
        for size in self.SIZES:
            x0, y0, x1, y1 = _fish_box(_FISH_EYE_BOX, size)
            assert 0 < x0 < x1 < size
            assert 0 < y0 < y1 < size
            mouth = _fish_points(_FISH_MOUTH, size)
            assert all(0 <= coord <= size for coord in mouth)

    def test_press_and_hover_scales_keep_the_fish_on_canvas(self) -> None:
        for size in self.SIZES:
            for scale in (0.97, 1.035):
                coords = _fish_points(_FISH_BODY, size, dy=1.0, scale=scale)
                assert all(0 <= c <= size for c in coords), (size, scale)
                for wag in (-13.0, 13.0):
                    tail = _fish_tail_points(size, wag, dy=1.0, scale=scale)
                    assert all(0 <= c <= size for c in tail), (size, scale, wag)

    def test_tail_wag_rotates_around_its_pivot(self) -> None:
        size = 44
        pivot_x, pivot_y = _FISH_TAIL_PIVOT
        assert _rotate_about(pivot_x, pivot_y, pivot_x, pivot_y, 15.0) == pytest.approx(
            (pivot_x, pivot_y)
        )

        neutral = _fish_tail_points(size, 0.0)
        wagged = _fish_tail_points(size, 15.0)
        assert neutral != wagged
        # Rotation must not push the fan off the canvas.
        assert all(0 <= c <= size for c in wagged)

    def test_tail_wag_is_bounded_for_the_animation_range(self) -> None:
        # The ticker uses ±13° while busy; sweep a wider range anyway.
        for wag in (-20.0, -13.0, 0.0, 13.0, 20.0):
            for size in self.SIZES:
                assert all(0 <= c <= size for c in _fish_tail_points(size, wag))

    def test_bubbles_rise_from_above_the_snout_and_stay_on_canvas(self) -> None:
        size = 44
        for step in range(12):
            phase = step * (2 * math.pi / 12)
            bubbles = _fish_bubble_positions(size, phase)
            assert len(bubbles) == 3
            for x, y, radius in bubbles:
                assert radius >= 1.0
                assert 0 <= x <= size
                assert 0 <= y <= size
                # Above the snout, never over the face.
                assert y < size * 0.36

        # A fixed bubble climbs as the phase advances.
        heights = [
            _fish_bubble_positions(size, phase)[0][1]
            for phase in (0.0, math.pi / 4, math.pi / 2, 3 * math.pi / 4)
        ]
        assert heights == sorted(heights, reverse=True)
        assert heights[0] - heights[-1] > size * 0.1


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
        # Sweep blends across the palette the ball actually paints with;
        # a colour equal to the transparent key would punch a hole in it.
        palette = ("#181825", "#1e1e2e", "#89b4fa", "#eff1f5", "#1e66f5",
                   "#ffffff", "#000000", "#313244")
        for a in palette:
            for b in palette:
                for t in (0.05, 0.16, 0.45, 0.5, 0.9, 0.95):
                    out = _blend(a, b, t)
                    assert len(out) == 7 and out[0] == "#"
                    int(out[1:], 16)  # parses
                    assert out != "#010203", (a, b, t)
