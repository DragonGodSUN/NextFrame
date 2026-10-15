"""Tests for the floating ball's pure placement helpers.

The tkinter widget tree needs a display, so only the clamp math — the part
that keeps the ball on screen across monitors, resolution changes and wild
drags — is unit tested here.
"""

from attach.overlay import _blend, _clamp_into_bounds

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
