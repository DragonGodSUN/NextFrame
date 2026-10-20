"""Animation-pack registry for the floating launcher.

The overlay asks this registry for a pack by id; an unknown id (an old config
from a removed pack, a typo, a hand-edited file) falls back to the default
instead of breaking the launcher. The right-click menu and the web quick panel
list ``available()`` so a newly registered pack shows up with no other code
change.
"""

from dataclasses import dataclass

from .base import BallPack, PackContext, box, circle_box, diamond, points, rotated, tones
from .fairy import FairyPack
from .fairy_eye import FairyEyePack
from .geo_fish import GeoFishPack
from .orbit import OrbitPack

# Fairy Eye is the default launcher face (the geometric fish stays available).
DEFAULT_PACK_ID = "fairy-eye"


@dataclass(frozen=True)
class PackInfo:
    """Public metadata for menus / API responses."""

    id: str
    label: str
    label_en: str


_PACKS: dict[str, BallPack] = {
    pack.id: pack
    for pack in (GeoFishPack(), OrbitPack(), FairyPack(), FairyEyePack())
}


def available() -> list[PackInfo]:
    """All registered packs in registration order."""
    return [PackInfo(p.id, p.label, p.label_en) for p in _PACKS.values()]


def pack_ids() -> tuple[str, ...]:
    return tuple(_PACKS)


def get_pack(pack_id: str | None) -> BallPack:
    """Look a pack up, falling back to the default for unknown ids."""
    return _PACKS.get(pack_id or "") or _PACKS[DEFAULT_PACK_ID]


def resolve(pack_id: str | None) -> str:
    """Canonical id for a config value (unknown → default)."""
    return get_pack(pack_id).id


__all__ = [
    "DEFAULT_PACK_ID",
    "PackContext",
    "PackInfo",
    "available",
    "box",
    "circle_box",
    "diamond",
    "get_pack",
    "pack_ids",
    "points",
    "resolve",
    "rotated",
    "tones",
]
