"""Tests for runtime — dev-vs-frozen path resolution and first-run bootstrap.

This module decides where a process reads its bundled assets and where it
writes user data. Getting it wrong breaks either the frozen release (writing
into a read-only PyInstaller temp dir) or a dev checkout (scattering .env and
projects/ somewhere unexpected), so the two roots are pinned here.
"""

from pathlib import Path

import pytest

import runtime


@pytest.fixture
def fake_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the writable root at a scratch directory."""
    home = tmp_path / "portable"
    home.mkdir()
    monkeypatch.setenv("NEXTFRAME_HOME", str(home))
    return home


class TestWritableRoot:
    def test_env_override_wins(self, fake_home: Path) -> None:
        assert runtime.writable_root() == fake_home.resolve()

    def test_override_is_expanded(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        monkeypatch.setenv("NEXTFRAME_HOME", str(tmp_path / "a" / ".." / "a"))
        (tmp_path / "a").mkdir()
        assert runtime.writable_root() == (tmp_path / "a").resolve()

    def test_defaults_to_repo_root_in_dev(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("NEXTFRAME_HOME", raising=False)
        assert not runtime.IS_FROZEN, "these tests must run unfrozen"
        # server/runtime.py -> server/ -> repository root
        assert runtime.writable_root() == Path(runtime.__file__).resolve().parent.parent


class TestResourceRoot:
    def test_dev_resource_root_is_repo_root(self) -> None:
        assert runtime.resource_root() == runtime.writable_root()

    def test_derived_paths_hang_off_writable_root(self, fake_home: Path) -> None:
        assert runtime.env_file() == fake_home / ".env"
        assert runtime.projects_dir() == fake_home / "projects"
        assert runtime.log_file() == fake_home / "logs" / "nextframe.log"


class TestTiktokenCache:
    def test_explicit_override_is_respected(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        target = tmp_path / "vocab"
        target.mkdir()
        monkeypatch.setenv("TIKTOKEN_CACHE_DIR", str(target))
        assert runtime.tiktoken_cache_dir() == target

    def test_falls_back_to_temp_cache_when_not_bundled(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """A dev checkout has no bundled vocabulary, so tiktoken's own temp
        cache must be used — otherwise a bare clone would look for a directory
        that the build script has not created yet."""
        monkeypatch.delenv("TIKTOKEN_CACHE_DIR", raising=False)
        monkeypatch.setattr(runtime, "resource_root", lambda: tmp_path)
        assert runtime.tiktoken_cache_dir().name == "data-gym-cache"

    def test_bundled_cache_is_preferred(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        bundled = tmp_path / "tiktoken_cache"
        bundled.mkdir()
        (bundled / "9b5ad71b2ce5302211f9c61530b329a4922fc6a4").write_bytes(b"blob")
        monkeypatch.delenv("TIKTOKEN_CACHE_DIR", raising=False)
        monkeypatch.setattr(runtime, "resource_root", lambda: tmp_path)
        assert runtime.tiktoken_cache_dir() == bundled

    def test_empty_bundled_cache_is_ignored(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """An empty directory would make tiktoken report a corrupt cache."""
        (tmp_path / "tiktoken_cache").mkdir()
        monkeypatch.delenv("TIKTOKEN_CACHE_DIR", raising=False)
        monkeypatch.setattr(runtime, "resource_root", lambda: tmp_path)
        assert runtime.tiktoken_cache_dir().name == "data-gym-cache"

    def test_cache_dir_is_pinned_at_import(self) -> None:
        import os

        assert os.environ["TIKTOKEN_CACHE_DIR"] == str(runtime.tiktoken_cache_dir())


class TestEnsureWritableLayout:
    def test_creates_data_dirs(self, fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(runtime, "resource_root", lambda: fake_home)
        runtime.ensure_writable_layout()
        assert (fake_home / "projects").is_dir()
        assert (fake_home / "logs").is_dir()

    def test_seeds_sample_project_on_first_run(
        self, fake_home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        source = fake_home / "sample_project"
        source.mkdir()
        (source / "00001_示例.md").write_text("# 示例\n", encoding="utf-8")
        monkeypatch.setattr(runtime, "resource_root", lambda: fake_home)

        runtime.ensure_writable_layout()

        seeded = fake_home / "projects" / runtime.SAMPLE_PROJECT_NAME
        assert (seeded / "00001_示例.md").read_text(encoding="utf-8") == "# 示例\n"

    def test_does_not_resurrect_a_deleted_sample(
        self, fake_home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Deleting the sample must stick — otherwise every launch recreates it."""
        source = fake_home / "sample_project"
        source.mkdir()
        (source / "00001_示例.md").write_text("# 示例\n", encoding="utf-8")
        monkeypatch.setattr(runtime, "resource_root", lambda: fake_home)

        runtime.ensure_writable_layout()  # first run seeds it
        seeded = fake_home / "projects" / runtime.SAMPLE_PROJECT_NAME
        assert seeded.is_dir()

        import shutil

        shutil.rmtree(seeded)
        runtime.ensure_writable_layout()  # second run must not re-seed

        assert not seeded.exists()

    def test_tolerates_missing_sample(self, fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """A bundle built without the sample still starts."""
        monkeypatch.setattr(runtime, "resource_root", lambda: fake_home / "nope")
        runtime.ensure_writable_layout()
        assert (fake_home / "projects").is_dir()

    def test_is_idempotent(self, fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(runtime, "resource_root", lambda: fake_home)
        runtime.ensure_writable_layout()
        runtime.ensure_writable_layout()
        assert (fake_home / "projects").is_dir()


class TestEnvExample:
    def test_prefers_bundled_example(
        self, fake_home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(runtime, "resource_root", lambda: fake_home)
        (fake_home / ".env.example").write_text("LLM_API_KEY=x\n", encoding="utf-8")
        assert runtime.env_example_file() == fake_home / ".env.example"

    def test_falls_back_to_writable_root(
        self, fake_home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(runtime, "resource_root", lambda: fake_home / "missing")
        assert runtime.env_example_file() == fake_home / ".env.example"


class TestSetupFileLogging:
    def test_no_redirect_when_unfrozen(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Dev keeps its console; only a windowed build needs the log file."""
        import sys

        monkeypatch.setattr(runtime, "IS_FROZEN", False)
        before = sys.stdout
        assert runtime.setup_file_logging() is None
        assert sys.stdout is before
