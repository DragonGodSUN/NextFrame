"""Tests for the backup service — atomic create, listing, and safe restore."""

import io
import os
import re
import shutil
import zipfile
from datetime import datetime
from pathlib import Path

import pytest

from services import backup_service as svc

# backup_YYYYMMDD_HHMMSS_ffffff.zip, with an optional _N collision suffix.
_BACKUP_NAME_RE = re.compile(r"^backup_\d{8}_\d{6}_\d{6}(?:_\d+)?\.zip$")


# ── Helpers ──────────────────────────────────────────────────────────────────


def _make_project(base: Path, name: str = "小说项目") -> Path:
    """A project with normal files plus every reserved directory."""
    project = base / name
    project.mkdir(parents=True)
    (project / "00001_开端.md").write_text("# 开端\n\n正文一。", encoding="utf-8")
    (project / "notes").mkdir()
    (project / "notes" / "大纲.txt").write_text("大纲内容", encoding="utf-8")
    (project / "_续写草稿").mkdir()
    (project / "_续写草稿" / "draft.md").write_text("草稿", encoding="utf-8")
    (project / "_续写草稿" / "nested").mkdir()
    (project / "_续写草稿" / "nested" / "deep.md").write_text("深层草稿", encoding="utf-8")
    (project / "_提示记录").mkdir()
    (project / "_提示记录" / "hint.json").write_text("{}", encoding="utf-8")
    (project / "_backups").mkdir()
    (project / "_backups" / "keep.txt").write_text("not a backup", encoding="utf-8")
    return project


def _backup_names(project: Path) -> list[str]:
    return sorted(p.name for p in (project / "_backups").glob("backup_*.zip"))


def _zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def _place_backup(project: Path, name: str, entries: dict[str, bytes]) -> Path:
    bdir = project / "_backups"
    bdir.mkdir(parents=True, exist_ok=True)
    path = bdir / name
    path.write_bytes(_zip_bytes(entries))
    return path


def _corrupt_crc_zip_bytes() -> bytes:
    """A structurally valid zip whose stored payload no longer matches its CRC."""
    payload = "原始正文内容AAAA".encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
        zf.writestr("00001_开端.md", payload)
    data = bytearray(buf.getvalue())
    idx = data.index(payload)
    data[idx] = ord("X")
    return bytes(data)


# ── create_backup ────────────────────────────────────────────────────────────


class TestCreateBackup:
    def test_returns_expected_keys_and_writes_archive(self, tmp_path):
        project = _make_project(tmp_path)

        result = svc.create_backup(str(project))

        assert result["status"] == "ok"
        assert _BACKUP_NAME_RE.match(result["backup_name"])
        assert result["backup_name"].startswith("backup_")
        assert Path(result["path"]) == project / "_backups" / result["backup_name"]
        assert Path(result["path"]).is_file()
        assert result["kept_count"] == 1
        assert result["removed_count"] == 0

    def test_excludes_reserved_directories_and_backup_dir(self, tmp_path):
        project = _make_project(tmp_path)

        result = svc.create_backup(str(project))

        with zipfile.ZipFile(result["path"]) as zf:
            names = set(zf.namelist())
            # Byte-for-byte copy of the project file (line endings included).
            assert zf.read("00001_开端.md") == (project / "00001_开端.md").read_bytes()
        # Only the normal project files; no drafts, hints, backups, or temp zip.
        assert names == {"00001_开端.md", "notes/大纲.txt"}
        assert not any(n.startswith(("_续写草稿", "_提示记录", "_backups")) for n in names)
        assert not any(n.endswith(".tmp") for n in names)

    def test_rapid_calls_get_unique_names(self, tmp_path):
        project = _make_project(tmp_path)

        names = [svc.create_backup(str(project))["backup_name"] for _ in range(3)]

        assert len(set(names)) == 3
        assert all(_BACKUP_NAME_RE.match(n) for n in names)
        assert sorted(names) == sorted(_backup_names(project))
        last = svc.create_backup(str(project))
        assert last["kept_count"] == 4

    def test_same_timestamp_collision_gets_numeric_suffix(self, tmp_path, monkeypatch):
        project = _make_project(tmp_path)

        class FrozenDatetime(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2026, 12, 14, 21, 17, 48, 123456)

        monkeypatch.setattr(svc, "datetime", FrozenDatetime)

        first = svc.create_backup(str(project))
        second = svc.create_backup(str(project))

        assert first["backup_name"] == "backup_20261214_211748_123456.zip"
        assert second["backup_name"] == "backup_20261214_211748_123456_1.zip"
        assert (project / "_backups" / first["backup_name"]).is_file()
        assert (project / "_backups" / second["backup_name"]).is_file()
        assert second["kept_count"] == 2

    def test_failed_replace_leaves_no_backup_or_temp_file(self, tmp_path, monkeypatch):
        project = _make_project(tmp_path)
        bdir = project / "_backups"

        def boom(src, dst):
            raise RuntimeError("replace failed")

        monkeypatch.setattr(svc.os, "replace", boom)

        with pytest.raises(RuntimeError):
            svc.create_backup(str(project))

        assert _backup_names(project) == []
        leftovers = [p.name for p in bdir.iterdir() if p.name != "keep.txt"]
        assert leftovers == []

    def test_retention_keeps_newest_keep_count(self, tmp_path):
        project = _make_project(tmp_path)
        first = svc.create_backup(str(project), keep_count=10)
        second = svc.create_backup(str(project), keep_count=10)
        third = svc.create_backup(str(project), keep_count=10)
        bdir = project / "_backups"
        # Deterministic mtimes: first (1e9) < third (1.5e9) < second (2e9).
        os.utime(bdir / first["backup_name"], (1_000_000_000, 1_000_000_000))
        os.utime(bdir / second["backup_name"], (2_000_000_000, 2_000_000_000))
        os.utime(bdir / third["backup_name"], (1_500_000_000, 1_500_000_000))

        result = svc.create_backup(str(project), keep_count=2)

        assert result["kept_count"] == 2
        assert result["removed_count"] == 2
        # New backup always survives; the next newest (second) is retained.
        assert set(_backup_names(project)) == {result["backup_name"], second["backup_name"]}
        assert not (bdir / first["backup_name"]).exists()
        assert not (bdir / third["backup_name"]).exists()
        # Non-backup files in _backups are untouched by retention.
        assert (bdir / "keep.txt").read_text(encoding="utf-8") == "not a backup"

    def test_keep_count_one_removes_all_older_backups(self, tmp_path):
        project = _make_project(tmp_path)
        svc.create_backup(str(project), keep_count=2)
        svc.create_backup(str(project), keep_count=2)

        result = svc.create_backup(str(project), keep_count=1)

        assert _backup_names(project) == [result["backup_name"]]
        assert result["kept_count"] == 1
        assert result["removed_count"] == 2

    def test_missing_folder_raises_file_not_found(self, tmp_path):
        with pytest.raises(FileNotFoundError, match="Project folder not found"):
            svc.create_backup(str(tmp_path / "nope"))

    def test_empty_folder_path_rejected(self, tmp_path):
        with pytest.raises(ValueError):
            svc.create_backup("")
        with pytest.raises(ValueError):
            svc.create_backup("   ")

    @pytest.mark.parametrize("keep_count", [0, -1])
    def test_invalid_keep_count_rejected(self, tmp_path, keep_count):
        project = _make_project(tmp_path)
        with pytest.raises(ValueError):
            svc.create_backup(str(project), keep_count=keep_count)
        assert _backup_names(project) == []


# ── list_backups ─────────────────────────────────────────────────────────────


class TestListBackups:
    def test_missing_project_raises_file_not_found(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            svc.list_backups(str(tmp_path / "missing"))

    def test_missing_backups_dir_returns_empty(self, tmp_path):
        project = tmp_path / "plain"
        project.mkdir()
        assert svc.list_backups(str(project)) == []

    def test_empty_backups_dir_returns_empty(self, tmp_path):
        project = tmp_path / "plain"
        (project / "_backups").mkdir(parents=True)
        assert svc.list_backups(str(project)) == []

    def test_newest_first_with_name_size_created(self, tmp_path):
        project = _make_project(tmp_path)
        first = svc.create_backup(str(project))
        second = svc.create_backup(str(project))
        third = svc.create_backup(str(project))
        bdir = project / "_backups"
        os.utime(bdir / first["backup_name"], (1_000_000_000, 1_000_000_000))
        os.utime(bdir / second["backup_name"], (2_000_000_000, 2_000_000_000))
        os.utime(bdir / third["backup_name"], (1_500_000_000, 1_500_000_000))

        entries = svc.list_backups(str(project))

        assert [e["name"] for e in entries] == [
            second["backup_name"],
            third["backup_name"],
            first["backup_name"],
        ]
        for entry, mtime in zip(entries, (2_000_000_000, 1_500_000_000, 1_000_000_000)):
            assert set(entry) == {"name", "size_bytes", "created"}
            assert entry["size_bytes"] == (bdir / entry["name"]).stat().st_size
            assert isinstance(entry["size_bytes"], int)
            assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", entry["created"])
            # created comes from the file mtime (not from the name timestamp).
            assert entry["created"] == datetime.fromtimestamp(mtime).isoformat(
                timespec="seconds"
            )

    def test_ignores_non_backup_entries(self, tmp_path):
        project = tmp_path / "p"
        bdir = project / "_backups"
        bdir.mkdir(parents=True)
        good = bdir / "backup_20260101_000000_000000.zip"
        good.write_bytes(_zip_bytes({"a.md": b"x"}))
        (bdir / "notes.txt").write_text("x", encoding="utf-8")
        (bdir / "backup_20260101_000000_000000.zip.tmp").write_text("x", encoding="utf-8")
        (bdir / ".tmp_backup_abc.tmp").write_text("x", encoding="utf-8")
        (bdir / "backup_x.txt").write_text("x", encoding="utf-8")
        (bdir / "backup_dir.zip").mkdir()  # directory named like a backup

        entries = svc.list_backups(str(project))

        assert [e["name"] for e in entries] == [good.name]


# ── restore_backup ───────────────────────────────────────────────────────────


class TestRestoreBackup:
    def test_overwrites_modified_and_restores_deleted_without_deleting_extras(
        self, tmp_path
    ):
        project = _make_project(tmp_path)
        (project / "00001_开端.md").write_text("# 开端\n\n备份时的正文。", encoding="utf-8")
        backup = svc.create_backup(str(project))

        # Mutate the project after the backup.
        (project / "00001_开端.md").write_text("# 开端\n\n被改坏了。", encoding="utf-8")
        shutil.rmtree(project / "notes")
        (project / "extra.md").write_text("备份之后新增", encoding="utf-8")

        result = svc.restore_backup(
            str(project), backup["backup_name"], create_safety_backup=False
        )

        assert result == {
            "status": "ok",
            "backup_name": backup["backup_name"],
            "restored": 2,
            "safety_backup": None,
        }
        assert (project / "00001_开端.md").read_text(encoding="utf-8") == "# 开端\n\n备份时的正文。"
        # Deleted file (and its directory) is recreated from the backup.
        assert (project / "notes" / "大纲.txt").read_text(encoding="utf-8") == "大纲内容"
        # Files absent from the backup are NOT deleted.
        assert (project / "extra.md").read_text(encoding="utf-8") == "备份之后新增"
        # Reserved dirs are neither in the backup nor touched by the restore.
        assert (project / "_续写草稿" / "draft.md").read_text(encoding="utf-8") == "草稿"
        assert (project / "_提示记录" / "hint.json").read_text(encoding="utf-8") == "{}"
        assert (project / "_backups" / "keep.txt").read_text(encoding="utf-8") == "not a backup"

    def test_safety_backup_captures_pre_restore_state(self, tmp_path):
        project = _make_project(tmp_path)
        backup = svc.create_backup(str(project))
        (project / "00001_开端.md").write_text("最新但未备份的内容", encoding="utf-8")

        result = svc.restore_backup(str(project), backup["backup_name"])

        assert result["status"] == "ok"
        assert result["restored"] == 2
        safety = result["safety_backup"]
        assert isinstance(safety, str)
        assert safety != backup["backup_name"]
        safety_path = project / "_backups" / safety
        assert safety_path.is_file()
        with zipfile.ZipFile(safety_path) as zf:
            assert zf.read("00001_开端.md").decode("utf-8") == "最新但未备份的内容"
        # Project is restored and the safety backup is discoverable via listing.
        assert (project / "00001_开端.md").read_text(encoding="utf-8") == "# 开端\n\n正文一。"
        names = [e["name"] for e in svc.list_backups(str(project))]
        assert safety in names

    def test_empty_backup_restores_zero_files(self, tmp_path):
        project = tmp_path / "empty"
        project.mkdir()
        backup = svc.create_backup(str(project))

        result = svc.restore_backup(
            str(project), backup["backup_name"], create_safety_backup=False
        )

        assert result == {
            "status": "ok",
            "backup_name": backup["backup_name"],
            "restored": 0,
            "safety_backup": None,
        }

    def test_missing_backup_file_is_file_not_found(self, tmp_path):
        project = _make_project(tmp_path)
        before = _backup_names(project)

        with pytest.raises(FileNotFoundError, match="Backup not found"):
            svc.restore_backup(str(project), "backup_20200101_000000_000000.zip")

        assert _backup_names(project) == before  # no safety backup created

    def test_missing_project_folder_is_file_not_found(self, tmp_path):
        with pytest.raises(FileNotFoundError, match="Project folder not found"):
            svc.restore_backup(
                str(tmp_path / "nope"), "backup_20200101_000000_000000.zip"
            )

    @pytest.mark.parametrize(
        "bad_name",
        [
            "",
            "   ",
            "../backup_20260101_000000_000000.zip",
            "..\\backup_20260101_000000_000000.zip",
            "sub/backup_20260101_000000_000000.zip",
            "sub\\backup_20260101_000000_000000.zip",
            "/abs/backup_20260101_000000_000000.zip",
            "C:\\evil\\backup_20260101_000000_000000.zip",
            "C:backup_20260101_000000_000000.zip",
            "backup_..zip",
            "backup_./evil.zip",
            "other.zip",
            "backup_x.txt",
            "backup_20260101_000000_000000.zip ",
        ],
    )
    def test_invalid_backup_name_rejected_without_touching_project(self, tmp_path, bad_name):
        project = _make_project(tmp_path)
        before = _backup_names(project)

        with pytest.raises(ValueError):
            svc.restore_backup(str(project), bad_name)

        assert _backup_names(project) == before  # no safety backup created
        assert (project / "00001_开端.md").read_text(encoding="utf-8") == "# 开端\n\n正文一。"

    def test_non_zip_file_rejected_without_touching_project(self, tmp_path):
        project = _make_project(tmp_path)
        bdir = project / "_backups"
        bad = bdir / "backup_20260101_000000_000000.zip"
        bad.write_bytes(b"this is definitely not a zip file")
        (project / "00001_开端.md").write_text("changed", encoding="utf-8")

        with pytest.raises(ValueError, match="Invalid backup archive"):
            svc.restore_backup(str(project), bad.name)

        assert (project / "00001_开端.md").read_text(encoding="utf-8") == "changed"
        assert _backup_names(project) == [bad.name]  # no safety backup created

    def test_crc_corrupted_zip_rejected_without_touching_project(self, tmp_path):
        project = _make_project(tmp_path)
        bdir = project / "_backups"
        bad = bdir / "backup_20260101_000000_000000.zip"
        bad.write_bytes(_corrupt_crc_zip_bytes())
        (project / "00001_开端.md").write_text("changed", encoding="utf-8")

        with pytest.raises(ValueError, match="backup archive"):
            svc.restore_backup(str(project), bad.name)

        assert (project / "00001_开端.md").read_text(encoding="utf-8") == "changed"
        assert _backup_names(project) == [bad.name]

    @pytest.mark.parametrize(
        "member",
        [
            "_backups/evil.zip",
            "_续写草稿/evil.md",
            "_提示记录/evil.json",
            "_Backups/evil.zip",
            "_续写草稿./evil.md",
            "../outside.txt",
            "sub/../../outside.txt",
            "..\\outside.txt",
            "/abs.txt",
            "C:/evil.txt",
            "C:\\evil.txt",
            "con.txt",
            "sub/a:b.txt",
            "sub/a?.txt",
            "sub/a.",
        ],
    )
    def test_unsafe_member_paths_rejected_before_touching_project(self, tmp_path, member):
        project = _make_project(tmp_path)
        backup_name = "backup_20260101_000000_000000.zip"
        _place_backup(
            project,
            backup_name,
            {"00001_开端.md": b"EVIL", "notes/大纲.txt": b"EVIL", member: b"evil"},
        )
        before = _backup_names(project)

        with pytest.raises(ValueError, match="backup"):
            svc.restore_backup(str(project), backup_name)

        assert (project / "00001_开端.md").read_text(encoding="utf-8") == "# 开端\n\n正文一。"
        assert (project / "notes" / "大纲.txt").read_text(encoding="utf-8") == "大纲内容"
        assert _backup_names(project) == before  # no safety backup created
        assert not (tmp_path / "outside.txt").exists()
        assert not (tmp_path / "abs.txt").exists()
        assert not (tmp_path / "evil.txt").exists()

    def test_symlink_member_rejected(self, tmp_path):
        project = _make_project(tmp_path)
        bdir = project / "_backups"
        path = bdir / "backup_20260101_000000_000000.zip"
        with zipfile.ZipFile(path, "w") as zf:
            link = zipfile.ZipInfo("link.md")
            link.external_attr = 0o120777 << 16
            zf.writestr(link, "/etc/passwd")

        with pytest.raises(ValueError, match="Unsafe path"):
            svc.restore_backup(str(project), path.name)

        assert not (project / "link.md").exists()
        assert _backup_names(project) == [path.name]

    def test_file_blocking_needed_directory_rejected_before_writing(self, tmp_path):
        project = _make_project(tmp_path)
        backup = svc.create_backup(str(project))
        # Replace the "notes" directory with a file; "notes/大纲.txt" can't land.
        shutil.rmtree(project / "notes")
        (project / "notes").write_text("blocking file", encoding="utf-8")
        (project / "00001_开端.md").write_text("changed", encoding="utf-8")
        before = _backup_names(project)

        with pytest.raises(ValueError, match="not a directory"):
            svc.restore_backup(str(project), backup["backup_name"])

        # Validation happened before any write: the first file wasn't restored.
        assert (project / "00001_开端.md").read_text(encoding="utf-8") == "changed"
        assert (project / "notes").read_text(encoding="utf-8") == "blocking file"
        assert _backup_names(project) == before  # no safety backup created

    def test_directory_blocking_file_target_rejected_before_writing(self, tmp_path):
        project = _make_project(tmp_path)
        backup = svc.create_backup(str(project))
        target = project / "00001_开端.md"
        target.unlink()
        target.mkdir()
        (project / "notes" / "大纲.txt").write_text("changed", encoding="utf-8")
        before = _backup_names(project)

        with pytest.raises(ValueError, match="target is a directory"):
            svc.restore_backup(str(project), backup["backup_name"])

        assert (project / "notes" / "大纲.txt").read_text(encoding="utf-8") == "changed"
        assert target.is_dir()
        assert _backup_names(project) == before

    def test_internally_conflicting_members_rejected_before_writing(self, tmp_path):
        project = _make_project(tmp_path)
        name = "backup_20260101_000000_000000.zip"
        _place_backup(
            project,
            name,
            {"00001_开端.md": b"EVIL", "clash": b"file", "clash/child.md": b"nested"},
        )
        before = _backup_names(project)

        with pytest.raises(ValueError, match="Conflicting paths"):
            svc.restore_backup(str(project), name)

        assert (project / "00001_开端.md").read_text(encoding="utf-8") == "# 开端\n\n正文一。"
        assert not (project / "clash").exists()
        assert _backup_names(project) == before

    def test_restore_does_not_leave_restore_temp_files(self, tmp_path):
        project = _make_project(tmp_path)
        backup = svc.create_backup(str(project))
        (project / "00001_开端.md").write_text("changed", encoding="utf-8")

        svc.restore_backup(str(project), backup["backup_name"], create_safety_backup=False)

        leftovers = [
            p
            for p in project.rglob("*")
            if p.is_file() and p.name.startswith((".restore_", ".tmp_backup_"))
        ]
        assert leftovers == []

    def test_restoring_old_backup_beyond_retention_still_works(self, tmp_path):
        """Safety-backup retention must not delete the archive being restored."""
        project = _make_project(tmp_path)
        bdir = project / "_backups"
        old = svc.create_backup(str(project))
        old_path = bdir / old["backup_name"]
        # Make the target the oldest backup by mtime, and pre-fill the retention
        # window so creating the safety backup would normally evict it.
        os.utime(old_path, (1_000_000_000, 1_000_000_000))
        for i in range(10):
            filler = bdir / f"backup_2026010{i + 1}_000000_000000.zip"
            filler.write_bytes(_zip_bytes({"filler.md": b"filler"}))
            os.utime(filler, (1_500_000_000 + i, 1_500_000_000 + i))
        (project / "00001_开端.md").write_text("changed", encoding="utf-8")

        result = svc.restore_backup(str(project), old["backup_name"])

        assert result["status"] == "ok"
        assert result["restored"] == 2
        assert (project / "00001_开端.md").read_text(encoding="utf-8") == "# 开端\n\n正文一。"
        assert result["safety_backup"] is not None
        assert (bdir / result["safety_backup"]).is_file()
