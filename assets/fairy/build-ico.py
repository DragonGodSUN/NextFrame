"""Assemble the multi-size Windows .ico for the Fairy icon.

PNG-compressed ICO entries are supported by Vista+ and by PyInstaller, so the
renderer can stay a plain System.Drawing script without an ICO encoder.

Usage: python build-ico.py <png-dir> <output.ico> [sizes...]
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

DEFAULT_SIZES = (16, 24, 32, 48, 64, 128, 256)


def build(png_dir: Path, out: Path, sizes: tuple[int, ...] = DEFAULT_SIZES) -> None:
    images: list[tuple[int, bytes]] = []
    for size in sizes:
        path = png_dir / f"fairy-icon-{size}.png"
        if not path.exists():
            raise SystemExit(f"missing {path}")
        images.append((size, path.read_bytes()))

    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries = b""
    payload = b""
    for size, data in images:
        # 0 means 256 in the ICO directory.
        dim = 0 if size >= 256 else size
        entries += struct.pack(
            "<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset + len(payload)
        )
        payload += data

    out.write_bytes(header + entries + payload)
    print(f"wrote {out} ({len(images)} sizes, {out.stat().st_size} bytes)")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    extra = tuple(int(value) for value in sys.argv[3:]) or DEFAULT_SIZES
    build(Path(sys.argv[1]), Path(sys.argv[2]), extra)
