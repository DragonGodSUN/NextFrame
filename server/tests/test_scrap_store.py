"""Tests for the scrap bin (废纸篓): bounded storage for unsaved attach
predictions."""

from pathlib import Path

import pytest

from services import scrap_store


@pytest.fixture
def bin_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    d = tmp_path / "废纸篓"
    monkeypatch.setattr(scrap_store, "scrap_dir", lambda: d)
    return d


def _write(name_hint: str, **kw) -> Path:
    defaults = dict(
        context="上下文",
        hint_text=f"预测内容 {name_hint}",
        mode="attach",
        temperature=1.2,
        capacity=100,
    )
    defaults.update(kw)
    return scrap_store.write_scrap(**defaults)


class TestWriteAndList:
    def test_write_creates_record_with_hint_template(self, bin_dir: Path) -> None:
        path = _write("a", reasoning_text="想想")

        content = path.read_text(encoding="utf-8")
        assert "- 模式: attach" in content
        assert "## 续写" in content
        assert "## 推理过程" in content
        assert "预测内容 a" in content

    def test_list_is_newest_first(self, bin_dir: Path) -> None:
        first = _write("first")
        second = _write("second")
        # Same-second filenames can collide; nudge mtimes apart deterministically.
        import os

        os.utime(first, (1000, 1000))
        os.utime(second, (2000, 2000))

        scraps = scrap_store.list_scraps()

        assert [s["name"] for s in scraps] == [second.name, first.name]
        assert scraps[0]["preview"].startswith("# 提示记录")

    def test_list_empty_when_no_bin(self, bin_dir: Path) -> None:
        assert scrap_store.list_scraps() == []


class TestCapacity:
    def test_write_prunes_beyond_capacity(self, bin_dir: Path) -> None:
        for i in range(5):
            import os

            p = _write(str(i), capacity=3)
            os.utime(p, (1000 + i, 1000 + i))

        remaining = sorted(bin_dir.glob("*.md"))
        assert len(remaining) == 3
        # Match by content, not by path: a pruned record's filename can be
        # recycled by a later same-second write, so path identity is unstable.
        joined = "\n".join(f.read_text(encoding="utf-8") for f in remaining)
        assert "预测内容 0" not in joined
        assert "预测内容 1" not in joined
        assert "预测内容 4" in joined

    def test_enforce_capacity_returns_removed(self, bin_dir: Path) -> None:
        for i in range(4):
            import os

            p = _write(str(i))
            os.utime(p, (1000 + i, 1000 + i))

        removed = scrap_store.enforce_capacity(2)

        assert len(removed) == 2
        assert len(list(bin_dir.glob("*.md"))) == 2

    def test_capacity_one_keeps_only_newest(self, bin_dir: Path) -> None:
        import os

        old = _write("old", capacity=1)
        os.utime(old, (1000, 1000))
        _write("new", capacity=1)

        files = list(bin_dir.glob("*.md"))
        assert len(files) == 1
        assert "new" in files[0].read_text(encoding="utf-8")


class TestClear:
    def test_clear_removes_everything(self, bin_dir: Path) -> None:
        _write("a")
        _write("b")

        scrap_store.clear_scraps()

        assert scrap_store.list_scraps() == []
        # The dir itself is gone; a later write recreates it.
        _write("c")
        assert len(scrap_store.list_scraps()) == 1

    def test_clear_without_bin_is_fine(self, bin_dir: Path) -> None:
        scrap_store.clear_scraps()  # must not raise
