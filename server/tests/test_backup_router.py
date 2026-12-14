"""HTTP-level tests for the /api/backup routes (FastAPI TestClient).

A minimal app containing only the backup router is used instead of importing
``main`` (which needs the runtime env/layout); this still exercises the real
paths, query parsing, request models and status mapping.
"""

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from routers import backup_router
from tests.test_backup_service import _backup_names, _make_project, _place_backup

MISSING_BACKUP = "backup_20200101_000000_000000.zip"


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(backup_router.router)
    return TestClient(app)


def _create(client: TestClient, project: Path, **extra) -> dict:
    resp = client.post("/api/backup/create", json={"folder_path": str(project), **extra})
    assert resp.status_code == 200, resp.text
    return resp.json()


class TestCreateEndpoint:
    def test_keeps_existing_request_and_response_shape(self, client, tmp_path):
        project = _make_project(tmp_path)

        data = _create(client, project)

        assert set(data) == {"status", "backup_name", "path", "kept_count", "removed_count"}
        assert data["status"] == "ok"
        assert data["backup_name"].startswith("backup_")
        assert data["backup_name"].endswith(".zip")
        assert Path(data["path"]) == project / "_backups" / data["backup_name"]
        assert Path(data["path"]).is_file()
        assert data["kept_count"] == 1
        assert data["removed_count"] == 0

    def test_keep_count_is_honoured(self, client, tmp_path):
        project = _make_project(tmp_path)
        _create(client, project, keep_count=2)
        _create(client, project, keep_count=2)

        data = _create(client, project, keep_count=2)

        assert data["kept_count"] == 2
        assert data["removed_count"] == 1
        assert len(_backup_names(project)) == 2

    def test_missing_folder_maps_to_404(self, client, tmp_path):
        resp = client.post(
            "/api/backup/create", json={"folder_path": str(tmp_path / "nope")}
        )

        assert resp.status_code == 404
        assert "Project folder not found" in resp.json()["detail"]

    def test_bad_keep_count_maps_to_422(self, client, tmp_path):
        project = _make_project(tmp_path)

        resp = client.post(
            "/api/backup/create", json={"folder_path": str(project), "keep_count": 0}
        )

        assert resp.status_code == 422


class TestListEndpoint:
    def test_lists_newest_first_with_contract_fields(self, client, tmp_path):
        project = _make_project(tmp_path)
        first = _create(client, project)
        second = _create(client, project)

        resp = client.get("/api/backup/list", params={"folder_path": str(project)})

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["count"] == 2
        assert [b["name"] for b in data["backups"]] == [
            second["backup_name"],
            first["backup_name"],
        ]
        for entry in data["backups"]:
            assert set(entry) == {"name", "size_bytes", "created"}
            assert isinstance(entry["size_bytes"], int)
            assert entry["size_bytes"] == (
                project / "_backups" / entry["name"]
            ).stat().st_size
            assert isinstance(entry["created"], str)
            assert len(entry["created"]) == 19
            assert entry["created"][10] == "T"

    def test_missing_backups_dir_returns_empty_list(self, client, tmp_path):
        project = tmp_path / "无备份项目"
        project.mkdir()

        resp = client.get("/api/backup/list", params={"folder_path": str(project)})

        assert resp.status_code == 200
        assert resp.json() == {"status": "ok", "backups": [], "count": 0}

    def test_missing_folder_maps_to_404(self, client, tmp_path):
        resp = client.get(
            "/api/backup/list", params={"folder_path": str(tmp_path / "nope")}
        )

        assert resp.status_code == 404
        assert "Project folder not found" in resp.json()["detail"]

    def test_missing_folder_path_query_is_422(self, client):
        resp = client.get("/api/backup/list")

        assert resp.status_code == 422


class TestRestoreEndpoint:
    def test_restore_happy_path_creates_safety_backup(self, client, tmp_path):
        project = _make_project(tmp_path)
        created = _create(client, project)
        (project / "00001_开端.md").write_text("最新未备份内容", encoding="utf-8")
        (project / "notes" / "大纲.txt").unlink()
        (project / "extra.md").write_text("新增文件", encoding="utf-8")

        resp = client.post(
            "/api/backup/restore",
            json={
                "folder_path": str(project),
                "backup_name": created["backup_name"],
            },
        )

        assert resp.status_code == 200
        data = resp.json()
        assert set(data) == {"status", "backup_name", "restored", "safety_backup"}
        assert data["status"] == "ok"
        assert data["backup_name"] == created["backup_name"]
        assert data["restored"] == 2
        assert isinstance(data["safety_backup"], str)
        assert data["safety_backup"] != created["backup_name"]
        # Restored content: modified file reverted, deleted file back, extra kept.
        assert (project / "00001_开端.md").read_text(encoding="utf-8") == "# 开端\n\n正文一。"
        assert (project / "notes" / "大纲.txt").read_text(encoding="utf-8") == "大纲内容"
        assert (project / "extra.md").read_text(encoding="utf-8") == "新增文件"
        # The safety backup shows up in the list endpoint.
        listed = client.get(
            "/api/backup/list", params={"folder_path": str(project)}
        ).json()
        assert data["safety_backup"] in [b["name"] for b in listed["backups"]]

    def test_safety_backup_can_be_disabled_through_optional_field(self, client, tmp_path):
        project = _make_project(tmp_path)
        created = _create(client, project)
        (project / "00001_开端.md").write_text("changed", encoding="utf-8")

        resp = client.post(
            "/api/backup/restore",
            json={
                "folder_path": str(project),
                "backup_name": created["backup_name"],
                "create_safety_backup": False,
            },
        )

        assert resp.status_code == 200
        data = resp.json()
        assert data["safety_backup"] is None
        assert data["restored"] == 2
        assert (project / "00001_开端.md").read_text(encoding="utf-8") == "# 开端\n\n正文一。"
        assert _backup_names(project) == [created["backup_name"]]

    def test_missing_backup_maps_to_404(self, client, tmp_path):
        project = _make_project(tmp_path)

        resp = client.post(
            "/api/backup/restore",
            json={"folder_path": str(project), "backup_name": MISSING_BACKUP},
        )

        assert resp.status_code == 404
        assert "Backup not found" in resp.json()["detail"]
        assert _backup_names(project) == []

    def test_missing_project_folder_maps_to_404(self, client, tmp_path):
        resp = client.post(
            "/api/backup/restore",
            json={
                "folder_path": str(tmp_path / "nope"),
                "backup_name": MISSING_BACKUP,
            },
        )

        assert resp.status_code == 404
        assert "Project folder not found" in resp.json()["detail"]

    @pytest.mark.parametrize(
        "bad_name",
        [
            "../backup_20260101_000000_000000.zip",
            "..\\backup_20260101_000000_000000.zip",
            "sub/backup_20260101_000000_000000.zip",
            "/abs/backup_20260101_000000_000000.zip",
            "C:\\evil\\backup_20260101_000000_000000.zip",
            "not_a_backup.zip",
            "backup_x.txt",
            "backup_..zip",
        ],
    )
    def test_invalid_backup_name_maps_to_400(self, client, tmp_path, bad_name):
        project = _make_project(tmp_path)
        before = _backup_names(project)

        resp = client.post(
            "/api/backup/restore",
            json={"folder_path": str(project), "backup_name": bad_name},
        )

        assert resp.status_code == 400
        assert "detail" in resp.json()
        assert _backup_names(project) == before  # no safety backup created
        assert (project / "00001_开端.md").read_text(encoding="utf-8") == "# 开端\n\n正文一。"

    def test_corrupt_zip_maps_to_400(self, client, tmp_path):
        project = _make_project(tmp_path)
        bad = project / "_backups" / MISSING_BACKUP
        bad.write_bytes(b"not a zip")
        before = _backup_names(project)
        (project / "00001_开端.md").write_text("changed", encoding="utf-8")

        resp = client.post(
            "/api/backup/restore",
            json={"folder_path": str(project), "backup_name": MISSING_BACKUP},
        )

        assert resp.status_code == 400
        assert "backup archive" in resp.json()["detail"]
        assert (project / "00001_开端.md").read_text(encoding="utf-8") == "changed"
        assert _backup_names(project) == before

    def test_reserved_dir_member_maps_to_400(self, client, tmp_path):
        project = _make_project(tmp_path)
        name = "backup_20260101_000000_000000.zip"
        _place_backup(project, name, {"_续写草稿/evil.md": b"evil"})
        before = _backup_names(project)

        resp = client.post(
            "/api/backup/restore",
            json={"folder_path": str(project), "backup_name": name},
        )

        assert resp.status_code == 400
        assert "reserved directory" in resp.json()["detail"]
        assert not (project / "_续写草稿" / "evil.md").exists()
        assert (project / "_续写草稿" / "draft.md").read_text(encoding="utf-8") == "草稿"
        assert _backup_names(project) == before

    def test_traversal_member_maps_to_400(self, client, tmp_path):
        project = _make_project(tmp_path)
        name = "backup_20260101_000000_000000.zip"
        _place_backup(project, name, {"../escaped.txt": b"evil"})
        before = _backup_names(project)

        resp = client.post(
            "/api/backup/restore",
            json={"folder_path": str(project), "backup_name": name},
        )

        assert resp.status_code == 400
        assert "Unsafe path" in resp.json()["detail"]
        assert not (tmp_path / "escaped.txt").exists()
        assert _backup_names(project) == before

    def test_missing_backup_name_is_422(self, client, tmp_path):
        project = _make_project(tmp_path)

        resp = client.post(
            "/api/backup/restore", json={"folder_path": str(project)}
        )

        assert resp.status_code == 422
