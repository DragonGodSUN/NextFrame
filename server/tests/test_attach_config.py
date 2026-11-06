"""Tests for the 挂载运行 (attach) fields in ConfigData persistence.

config.json holds the attach settings; the .env side is faked out so tests
never touch the developer's real .env.
"""

import json
from pathlib import Path

import pytest

from models.config import ConfigData
from services import config_service


@pytest.fixture
def config_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect config.json to a temp dir and neutralise the .env layer."""
    monkeypatch.setattr(config_service, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config_service, "CONFIG_FILE", tmp_path / "config.json")
    monkeypatch.setattr(config_service, "ensure_env", lambda: None)
    monkeypatch.setattr(config_service, "read_llm_from_env", lambda: {})
    monkeypatch.setattr(
        config_service, "write_llm_to_env", lambda llm_dict, api_key=None: None
    )
    return tmp_path


class TestDefaults:
    def test_attach_defaults(self) -> None:
        cfg = ConfigData()

        assert cfg.attach_enabled is False  # privacy default: off until confirmed on
        assert cfg.attach_hotkey == "f2"
        assert cfg.attach_mode == "hint"
        assert cfg.attach_word_count == 100
        assert cfg.attach_temperature == 1.2
        assert cfg.attach_copy_delay == 0.25
        assert cfg.attach_save_folder == ""
        assert cfg.attach_theme == "dark"
        assert cfg.attach_ball_enabled is True
        assert cfg.attach_ball_size == 72
        assert cfg.attach_ball_pack == "fairy-eye"
        assert cfg.attach_ball_intensity == 1.0
        assert cfg.attach_ball_glitch is True
        assert cfg.attach_context == "selection"
        assert cfg.attach_scrap_enabled is True
        assert cfg.attach_scrap_capacity == 100
        assert cfg.attach_context_chars == 0  # 0 = send the full prefix

    def test_attach_fields_persist_in_config_json(self, config_home: Path) -> None:
        cfg = ConfigData(
            attach_enabled=False,
            attach_hotkey="ctrl+shift+space",
            attach_mode="guide",
            attach_word_count=200,
            attach_temperature=0.8,
            attach_copy_delay=0.4,
            attach_save_folder=r"D:\我的小说",
            attach_theme="light",
            attach_ball_enabled=False,
            attach_ball_size=56,
            attach_ball_pack="orbit",
            attach_ball_intensity=0.7,
            attach_ball_glitch=False,
            attach_context="cursor",
            attach_scrap_enabled=False,
            attach_scrap_capacity=250,
            attach_context_chars=8000,
        )

        config_service.save_config(cfg)
        loaded = config_service.load_config()

        assert loaded.attach_enabled is False
        assert loaded.attach_hotkey == "ctrl+shift+space"
        assert loaded.attach_mode == "guide"
        assert loaded.attach_word_count == 200
        assert loaded.attach_temperature == 0.8
        assert loaded.attach_copy_delay == 0.4
        assert loaded.attach_save_folder == r"D:\我的小说"
        assert loaded.attach_theme == "light"
        assert loaded.attach_ball_enabled is False
        assert loaded.attach_ball_size == 56
        assert loaded.attach_ball_pack == "orbit"
        assert loaded.attach_ball_intensity == 0.7
        assert loaded.attach_ball_glitch is False
        assert loaded.attach_context == "cursor"
        assert loaded.attach_scrap_enabled is False
        assert loaded.attach_scrap_capacity == 250
        assert loaded.attach_context_chars == 8000

    def test_config_json_with_only_attach_fields_loads(self, config_home: Path) -> None:
        """A config.json written by a newer build carries the attach keys;
        loading still fills every other field from defaults."""
        (config_home / "config.json").write_text(
            json.dumps({"attach_hotkey": "f4", "attach_mode": "guide"}),
            encoding="utf-8",
        )

        loaded = config_service.load_config()

        assert loaded.attach_hotkey == "f4"
        assert loaded.attach_mode == "guide"
        assert loaded.draft_word_count == 3000  # untouched default

    def test_validation_bounds(self) -> None:
        import pydantic

        with pytest.raises(pydantic.ValidationError):
            ConfigData(attach_word_count=10)  # below 20
        with pytest.raises(pydantic.ValidationError):
            ConfigData(attach_copy_delay=5.0)  # above 2.0
        with pytest.raises(pydantic.ValidationError):
            ConfigData(attach_temperature=3.0)  # above 2.0
        with pytest.raises(pydantic.ValidationError):
            ConfigData(attach_ball_size=31)  # below 32
        with pytest.raises(pydantic.ValidationError):
            ConfigData(attach_ball_size=257)  # above 256
        with pytest.raises(pydantic.ValidationError):
            ConfigData(attach_context_chars=-1)  # negative
        with pytest.raises(pydantic.ValidationError):
            ConfigData(attach_context_chars=1000001)  # above the sanity ceiling
        assert ConfigData(attach_context_chars=0).attach_context_chars == 0  # 0 = full prefix
        with pytest.raises(pydantic.ValidationError):
            ConfigData(attach_ball_intensity=0.3)  # below 0.4
        with pytest.raises(pydantic.ValidationError):
            ConfigData(attach_ball_intensity=1.7)  # above 1.6

    @pytest.mark.parametrize("size", [32, 40, 96, 160, 200, 256])
    def test_expanded_ball_size_range_is_accepted(self, size: int) -> None:
        assert ConfigData(attach_ball_size=size).attach_ball_size == size

    @pytest.mark.parametrize("intensity", [0.4, 0.7, 1.0, 1.3, 1.6])
    def test_ball_intensity_range_is_accepted(self, intensity: float) -> None:
        assert ConfigData(
            attach_ball_intensity=intensity
        ).attach_ball_intensity == intensity

    def test_default_animation_pack_matches_the_registry_default(self) -> None:
        from attach.packs import DEFAULT_PACK_ID

        assert ConfigData().attach_ball_pack == DEFAULT_PACK_ID
