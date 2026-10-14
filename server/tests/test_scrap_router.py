"""Tests for the /api/scrap endpoints."""

import pytest

from routers import scrap_router
from services import scrap_store


@pytest.fixture
def bin_dir(tmp_path, monkeypatch: pytest.MonkeyPatch):
    d = tmp_path / "废纸篓"
    monkeypatch.setattr(scrap_store, "scrap_dir", lambda: d)
    return d


class TestListEndpoint:
    async def test_reports_count_capacity_enabled(
        self, bin_dir, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from models.config import ConfigData

        scrap_store.write_scrap(context="c", hint_text="t", mode="attach", temperature=1.0)
        monkeypatch.setattr(
            scrap_router, "load_config", lambda: ConfigData(
                attach_scrap_capacity=55, attach_scrap_enabled=True,
            )
        )

        result = await scrap_router.list_scrap()

        assert result["status"] == "ok"
        assert result["count"] == 1
        assert result["capacity"] == 55
        assert result["enabled"] is True

    async def test_empty_bin(self, bin_dir, monkeypatch: pytest.MonkeyPatch) -> None:
        from models.config import ConfigData

        monkeypatch.setattr(scrap_router, "load_config", lambda: ConfigData())

        result = await scrap_router.list_scrap()

        assert result["count"] == 0
        assert result["scraps"] == []


class TestReadEndpoint:
    async def test_reads_files_inside_the_bin(self, bin_dir) -> None:
        p = scrap_store.write_scrap(context="c", hint_text="正文内容", mode="attach", temperature=1.0)

        result = await scrap_router.read_scrap(file_path=str(p))

        assert result["status"] == "ok"
        assert "正文内容" in result["content"]

    async def test_rejects_files_outside_the_bin(self, tmp_path) -> None:
        from fastapi import HTTPException

        outsider = tmp_path / "evil.md"
        outsider.write_text("secret", encoding="utf-8")

        with pytest.raises(HTTPException) as exc:
            await scrap_router.read_scrap(file_path=str(outsider))
        assert exc.value.status_code == 400

    async def test_missing_file_is_404(self, bin_dir) -> None:
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc:
            await scrap_router.read_scrap(file_path=str(bin_dir / "nope.md"))
        assert exc.value.status_code == 404


class TestClearEndpoint:
    async def test_clear_empties_the_bin(self, bin_dir) -> None:
        scrap_store.write_scrap(context="c", hint_text="t", mode="attach", temperature=1.0)

        result = await scrap_router.clear_scrap()

        assert result == {"status": "ok"}
        assert scrap_store.list_scraps() == []
