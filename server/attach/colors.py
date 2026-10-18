"""Colour helpers shared by the overlay card and the animation packs.

The launcher windows use a Windows colour key for transparency, so there is no
alpha channel: every soft shade (rim band, halo, glow, particle) has to be
pre-blended into an opaque ``#rrggbb`` here.
"""

# Magic colour turned fully transparent on Windows: anything painted in it
# becomes a hole in the window.
TRANSPARENT_KEY = "#010203"


def blend(a: str, b: str, t: float) -> str:
    """Mix two ``#rrggbb`` colours (t=0 → a, t=1 → b, channels clamped).

    The result is never the transparent key — a shade that happened to land on
    it would punch a hole in the window.
    """
    def chan(i: int) -> int:
        lo, hi = int(a[i:i + 2], 16), int(b[i:i + 2], 16)
        return max(0, min(255, round(lo + (hi - lo) * t)))

    out = f"#{chan(1):02x}{chan(3):02x}{chan(5):02x}"
    if out == TRANSPARENT_KEY:
        out = "#010204"
    return out
