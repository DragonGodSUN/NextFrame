"""Warm ``packaging/tiktoken_cache`` so the frozen build works offline.

``services/scan_service.py`` calls ``tiktoken.get_encoding("cl100k_base")`` at
import time. tiktoken resolves the vocabulary by downloading
``cl100k_base.tiktoken`` unless it finds it in ``TIKTOKEN_CACHE_DIR`` — and a
user on a fresh machine has no network guarantee. So the build ships the file.

The cache stores blobs under the sha1 of their source URL, so the only safe way
to populate it is to let tiktoken do the fetching: this script first copies any
locally cached blob (no network) and only then falls back to a download.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

TARGET = Path(__file__).resolve().parent / "tiktoken_cache"
ENCODING = "cl100k_base"


def _copy_existing_cache() -> int:
    """Copy tiktoken's ambient temp cache into the target, if it has one."""
    source = Path(tempfile.gettempdir()) / "data-gym-cache"
    if not source.is_dir():
        return 0

    copied = 0
    for blob in source.iterdir():
        destination = TARGET / blob.name
        if blob.is_file() and not destination.exists():
            shutil.copy2(blob, destination)
            copied += 1
    return copied


def main() -> int:
    TARGET.mkdir(parents=True, exist_ok=True)

    copied = _copy_existing_cache()
    if copied:
        print(f"copied {copied} cached vocabulary blob(s) from the local temp cache")

    # Point tiktoken at the target *before* importing it.
    os.environ["TIKTOKEN_CACHE_DIR"] = str(TARGET)

    import tiktoken  # noqa: E402  (must follow the env var)

    tiktoken.get_encoding(ENCODING)

    blobs = [p for p in TARGET.iterdir() if p.is_file()]
    if not blobs:
        print(
            f"ERROR: no vocabulary blob in {TARGET}. "
            "The frozen build would need network access on first run.",
            file=sys.stderr,
        )
        return 1

    for blob in blobs:
        print(f"  {blob.name}  ({blob.stat().st_size:,} bytes)")
    print(f"tiktoken cache ready: {TARGET} ({len(blobs)} file(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
