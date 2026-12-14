"""Tests for the mount-run pipeline: context capture, prompt choice,
streaming fan-out to the overlay card, record saving — with the LLM,
clipboard and card all faked out."""

from pathlib import Path

import pytest

import attach.worker as worker
from models.config import ConfigData
from services.llm_client import LLMChunk, LLMError


class FakeOverlay:
    def __init__(self) -> None:
        self.events: list[dict] = []
        self.available = True
        self.ball_visible: bool | None = None
        self.ball_size: int | None = None
        self.ball_mode: str | None = None
        self.ball_context: str | None = None
        self.ball_pack: str | None = None
        self.ball_intensity: float | None = None
        self.ball_glitch: bool | None = None
        self.ball_renderer: str | None = None
        self.ball_glow: float | None = None
        self.attach_enabled: bool | None = None
        self.ball_states: list[str] = []

    def ensure_started(self) -> bool:
        return True

    def show(self, event: dict) -> None:
        self.events.append(event)

    def close(self) -> None:
        self.events.append({"type": "close"})

    def set_ball(
        self, visible: bool, theme: str = "dark", size: int | None = None,
        mode: str | None = None, context: str | None = None,
        pack: str | None = None, attach_enabled: bool | None = None,
        intensity: float | None = None, glitch: bool | None = None,
        renderer: str | None = None, glow: float | None = None,
    ) -> None:
        self.ball_visible = visible
        self.ball_size = size
        self.ball_mode = mode
        self.ball_context = context
        self.ball_pack = pack
        self.ball_intensity = intensity
        self.ball_glitch = glitch
        self.ball_renderer = renderer
        self.ball_glow = glow
        self.attach_enabled = attach_enabled if attach_enabled is not None else self.attach_enabled

    def ball_state(self, state: str) -> None:
        self.ball_states.append(state)


class FakeLLMClient:
    """Records the call and replays scripted chunks."""

    script: list[LLMChunk] = []
    calls: list[dict] = []
    error: Exception | None = None

    def __init__(self, cfg: ConfigData) -> None:
        self.cfg = cfg

    async def stream(self, *, system, user, max_tokens, temperature, timeout=None, **kw):
        FakeLLMClient.calls.append({
            "system": system, "user": user,
            "max_tokens": max_tokens, "temperature": temperature,
        })
        if FakeLLMClient.error is not None:
            raise FakeLLMClient.error
        for chunk in FakeLLMClient.script:
            yield chunk


@pytest.fixture(autouse=True)
def _quiet_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """Default tests to a quiet environment: no recent web trigger, a
    foreground title without any NextFrame marker (the real heuristic reads
    the actual test-runner window title, which is not hermetic), and no
    0.15 s pre-capture pause."""
    monkeypatch.setattr(worker, "should_yield", lambda: False)
    monkeypatch.setattr(worker, "PRE_CAPTURE_PAUSE", 0.0)


@pytest.fixture
def overlay(monkeypatch: pytest.MonkeyPatch) -> FakeOverlay:
    fake = FakeOverlay()
    monkeypatch.setattr(worker, "_state", worker._State())
    monkeypatch.setattr(worker._state, "overlay", fake)
    return fake


@pytest.fixture
def llm(monkeypatch: pytest.MonkeyPatch) -> type[FakeLLMClient]:
    FakeLLMClient.script = [
        LLMChunk(text="夜里"),
        LLMChunk(text="落雨"),
        LLMChunk(
            done=True, full_text="夜里落雨", full_reasoning="想想",
            prompt_tokens=1234, completion_tokens=56,
            cache_hit_tokens=1100, cache_miss_tokens=134,
        ),
    ]
    FakeLLMClient.calls = []
    FakeLLMClient.error = None
    monkeypatch.setattr(worker, "LLMClient", FakeLLMClient)
    return FakeLLMClient


@pytest.fixture
def captured(monkeypatch: pytest.MonkeyPatch):
    holder = {"text": "她在门后停了下来", "calls": 0, "mode": None}

    def fake_capture_for_mode(copy_delay=0.25, backend=None, mode="selection"):
        holder["calls"] += 1
        holder["mode"] = mode
        text = holder["text"]
        return (text, mode) if text is not None else (None, mode)

    monkeypatch.setattr(worker, "capture_for_mode", fake_capture_for_mode)
    return holder


@pytest.fixture
def cfg(tmp_path: Path) -> ConfigData:
    return ConfigData(llm_api_key="sk-test", attach_save_folder=str(tmp_path))


def _events_of_type(overlay: FakeOverlay, kind: str) -> list[dict]:
    return [e for e in overlay.events if e.get("type") == kind]


class TestHintPipeline:
    def test_happy_path_streams_to_the_card(self, overlay, llm, captured, cfg) -> None:
        worker._pipeline(cfg, None)

        kinds = [e["type"] for e in overlay.events]
        assert kinds[0] == "start"
        assert kinds[-1] == "done"
        texts = "".join(e["text"] for e in _events_of_type(overlay, "text"))
        assert texts == "夜里落雨"
        reasoning = "".join(e["text"] for e in _events_of_type(overlay, "reasoning"))
        assert reasoning == "想想"

    def test_done_event_carries_token_usage(self, overlay, llm, captured, cfg) -> None:
        """The terminal chunk's usage must reach the card footer, not be
        dropped on the floor."""
        worker._pipeline(cfg, None)

        done = _events_of_type(overlay, "done")[-1]
        assert done["usage"] == {
            "prompt_tokens": 1234,
            "completion_tokens": 56,
            "cache_hit_tokens": 1100,
            "cache_miss_tokens": 134,
        }

    def test_context_cap_cuts_to_the_configured_tail(self, overlay, llm, captured, cfg) -> None:
        """attach_context_chars > 0 keeps the tail nearest the caret."""
        captured["text"] = "前文铺垫。" * 30 + "她在门后停了下来"
        cfg.attach_context_chars = 12

        worker._pipeline(cfg, None)

        full = captured["text"]
        assert llm.calls[0]["user"] == full[-12:]

    def test_zero_context_cap_sends_everything(self, overlay, llm, captured, cfg) -> None:
        """The default (0) sends the whole captured prefix — the old
        hardcoded 4000-char cut is gone."""
        captured["text"] = "她" * 5000

        worker._pipeline(cfg, None)

        assert llm.calls[0]["user"] == "她" * 5000

    def test_hint_prompt_and_budget(self, overlay, llm, captured, cfg) -> None:
        worker._pipeline(cfg, None)

        call = llm.calls[0]
        assert "续写" in call["system"]
        assert "100" in call["system"]
        assert call["temperature"] == cfg.attach_temperature
        assert call["max_tokens"] == cfg.llm_max_tokens  # thinking off → no multiplier

    def test_start_event_names_the_effective_context(
        self, overlay, llm, captured, cfg
    ) -> None:
        # The card's chip reads "💡 续写 · 选中" from this field.
        worker._pipeline(cfg, None)

        assert _events_of_type(overlay, "start")[0]["context"] == "selection"

    def test_guide_mode_uses_guidance_prompt(self, overlay, llm, captured, cfg) -> None:
        cfg.attach_mode = "guide"

        worker._pipeline(cfg, None)

        assert "编辑" in llm.calls[0]["system"]
        assert _events_of_type(overlay, "start")[0]["mode"] == "guide"

    def test_thinking_mode_multiplies_budget(self, overlay, llm, captured, cfg) -> None:
        cfg.thinking_enabled = True

        worker._pipeline(cfg, None)

        # hint_thinking starts with 根据前文, plain hint does not.
        assert "根据前文" in llm.calls[0]["system"]
        assert llm.calls[0]["max_tokens"] == cfg.llm_max_tokens * 5

    def test_explicit_context_skips_capture(
        self, overlay, llm, captured, cfg, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(worker, "should_yield", lambda: pytest.fail("must not check yield"))

        worker._pipeline(cfg, "手动给出的上下文")

        assert captured["calls"] == 0
        assert llm.calls[0]["user"] == "手动给出的上下文"

    def test_setup_prefix_prepended_when_save_folder_set(
        self, overlay, llm, captured, cfg, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(worker, "build_settings_prefix", lambda settings: "【设定：怪奇幻想】")

        worker._pipeline(cfg, None)

        assert llm.calls[0]["user"].startswith("【设定：怪奇幻想】")


class TestPipelineFailures:
    def test_no_api_key_shows_error(self, overlay, llm, captured, cfg) -> None:
        cfg.llm_api_key = ""

        worker._pipeline(cfg, None)

        assert llm.calls == []
        assert "API key" in _events_of_type(overlay, "error")[0]["message"]

    def test_empty_capture_shows_notice(self, overlay, llm, captured, cfg) -> None:
        captured["text"] = None

        worker._pipeline(cfg, None)

        assert llm.calls == []
        assert "未检测到选中" in _events_of_type(overlay, "notice")[0]["message"]

    def test_web_ui_recently_triggered_stands_aside(
        self, overlay, llm, captured, cfg, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(worker, "should_yield", lambda: True)

        worker._pipeline(cfg, None)

        assert overlay.events == []  # silent — the in-app card is showing
        assert llm.calls == []

    def test_yield_after_capture_also_stands_aside(
        self, overlay, llm, captured, cfg, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The web request can land while the clipboard round-trip runs: the
        pre-capture check passes, the post-capture one fails."""
        calls = {"n": 0}

        def flaky():
            calls["n"] += 1
            return calls["n"] > 1

        monkeypatch.setattr(worker, "should_yield", flaky)

        worker._pipeline(cfg, None)

        assert overlay.events == []
        assert llm.calls == []

    def test_llm_error_lands_on_the_card(self, overlay, llm, captured, cfg) -> None:
        llm.error = LLMError("LLM API error (HTTP 401): bad key")

        worker._pipeline(cfg, None)

        assert "401" in _events_of_type(overlay, "error")[0]["message"]
        assert _events_of_type(overlay, "done") == []

    def test_empty_model_output_gets_placeholder(self, overlay, llm, captured, cfg) -> None:
        llm.script = [LLMChunk(done=True, full_text="")]

        worker._pipeline(cfg, None)

        done = _events_of_type(overlay, "done")[0]
        assert "没有返回内容" in done.get("message", "")


class TestForceAndCaptureModes:
    def test_force_bypasses_the_yield_guard(self, overlay, llm, captured, cfg, monkeypatch) -> None:
        monkeypatch.setattr(worker, "should_yield", lambda: True)

        worker._pipeline(cfg, None, force=True)

        assert llm.calls, "ball/API triggers must run even with a recent web trigger"

    def test_document_mode_asks_capture_for_full_text(self, overlay, llm, captured, cfg) -> None:
        cfg.attach_context = "document"

        worker._pipeline(cfg, None)

        assert captured["mode"] == "document"
        assert llm.calls[0]["user"] == "她在门后停了下来"

    def test_cursor_mode_asks_capture_for_text_before_caret(self, overlay, llm, captured, cfg) -> None:
        cfg.attach_context = "cursor"

        worker._pipeline(cfg, None)

        assert captured["mode"] == "cursor"
        assert llm.calls[0]["user"] == "她在门后停了下来"

    def test_selection_mode_keeps_default_capture(self, overlay, llm, captured, cfg) -> None:
        worker._pipeline(cfg, None)

        assert captured["mode"] == "selection"

    def test_bogus_context_value_falls_back_to_selection(self, overlay, llm, captured, cfg) -> None:
        cfg.attach_context = "bogus"

        worker._pipeline(cfg, None)

        assert captured["mode"] == "selection"

    def test_notice_wording_follows_the_mode(self, overlay, llm, captured, cfg) -> None:
        captured["text"] = None

        cfg.attach_context = "cursor"
        worker._pipeline(cfg, None)
        cursor_msg = _events_of_type(overlay, "notice")[0]["message"]

        overlay.events.clear()
        cfg.attach_context = "document"
        worker._pipeline(cfg, None)
        document_msg = _events_of_type(overlay, "notice")[0]["message"]

        assert "光标前" in cursor_msg
        assert "可抓取" in document_msg


class TestRecordSaving:
    @pytest.fixture(autouse=True)
    def scrap_bin(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
        """Redirect the scrap bin to a temp dir for every saving test."""
        from services import scrap_store

        bin_dir = tmp_path / "废纸篓"
        monkeypatch.setattr(scrap_store, "scrap_dir", lambda: bin_dir)
        return bin_dir

    def test_record_written_with_attach_mode(
        self, overlay, llm, captured, cfg, tmp_path: Path
    ) -> None:
        worker._pipeline(cfg, None)

        records = list((tmp_path / "_提示记录").glob("*.md"))
        assert len(records) == 1
        content = records[0].read_text(encoding="utf-8")
        assert "- 模式: attach" in content
        assert "## 续写" in content
        assert "夜里落雨" in content
        saved = _events_of_type(overlay, "saved")[0]
        assert saved["name"] == records[0].name
        assert not saved.get("scrap")  # a real save, not a scrap

    def test_no_record_without_save_folder_or_bin(
        self, overlay, llm, captured, cfg
    ) -> None:
        cfg.attach_save_folder = ""
        cfg.attach_scrap_enabled = False

        worker._pipeline(cfg, None)

        assert _events_of_type(overlay, "saved") == []

    def test_unsaved_prediction_lands_in_scrap_bin(
        self, overlay, llm, captured, cfg, scrap_bin: Path
    ) -> None:
        cfg.attach_save_folder = ""

        worker._pipeline(cfg, None)

        scraps = list(scrap_bin.glob("*.md"))
        assert len(scraps) == 1
        content = scraps[0].read_text(encoding="utf-8")
        assert "- 模式: attach" in content
        assert "夜里落雨" in content
        saved = _events_of_type(overlay, "saved")[0]
        assert saved["scrap"] is True
        assert saved["name"] == scraps[0].name

    def test_project_save_beats_the_scrap_bin(
        self, overlay, llm, captured, cfg, scrap_bin: Path
    ) -> None:
        """With a save folder configured nothing goes to the bin."""
        worker._pipeline(cfg, None)  # cfg has attach_save_folder set

        assert list(scrap_bin.glob("*.md")) == []

    def test_scrap_failure_does_not_break_the_card(
        self, overlay, llm, captured, cfg, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from services import scrap_store

        cfg.attach_save_folder = ""
        monkeypatch.setattr(
            scrap_store, "write_scrap", lambda **kw: (_ for _ in ()).throw(OSError("disk full"))
        )

        worker._pipeline(cfg, None)  # must not raise

        assert _events_of_type(overlay, "done")  # card still completes


class TestBusyAndTrigger:
    def test_trigger_now_disabled(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(worker, "load_config", lambda: ConfigData(attach_enabled=False))

        assert worker.trigger_now() == {"status": "disabled"}

    def test_trigger_now_accepted_and_sets_busy(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(worker, "_state", worker._State())
        created = []

        class FakeThread:
            def __init__(self, **kwargs):
                created.append(kwargs)

            def start(self):
                pass

        monkeypatch.setattr(worker.threading, "Thread", FakeThread)
        monkeypatch.setattr(
            worker, "load_config",
        lambda: ConfigData(attach_enabled=True, llm_api_key="sk")
        )

        assert worker.trigger_now() == {"status": "accepted"}
        assert worker._state.busy is True
        assert created and created[0]["daemon"] is True

    def test_trigger_now_busy_is_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(worker, "_state", worker._State())
        worker._state.busy = True

        assert worker.trigger_now(context="x") == {"status": "busy"}
        # busy must still be settable back — the pipeline's finally owns that.
        worker._state.busy = False

    def test_trigger_from_ball_forces_and_flags_busy(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(worker, "_state", worker._State())
        overlay = FakeOverlay()
        monkeypatch.setattr(worker._state, "overlay", overlay)

        class FakeThread:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

            def start(self):
                pass

        monkeypatch.setattr(worker.threading, "Thread", FakeThread)
        monkeypatch.setattr(
            worker, "load_config",
        lambda: ConfigData(attach_enabled=True, llm_api_key="sk")
        )

        assert worker.trigger_from_ball() == {"status": "accepted"}
        assert worker._state.busy is True
        assert overlay.ball_states == ["busy"]

    def test_trigger_from_ball_disabled(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            worker, "load_config", lambda: ConfigData(attach_enabled=False)
        )

        assert worker.trigger_from_ball() == {"status": "disabled"}


class TestRunPipelineAlwaysReleasesBusy:
    def test_busy_released_after_success(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(worker, "_state", worker._State())
        overlay = FakeOverlay()
        monkeypatch.setattr(worker._state, "overlay", overlay)
        monkeypatch.setattr(
            worker, "_pipeline", lambda cfg, ctx, force=False: None  # instant success
        )
        worker._state.busy = True
        worker._sync_ball_state()

        worker._run_pipeline(ConfigData(), None)

        assert worker._state.busy is False
        assert overlay.ball_states == ["busy", "idle"]

    def test_busy_released_after_crash(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(worker, "_state", worker._State())

        def boom(cfg, ctx, force=False):
            raise RuntimeError("unexpected")

        monkeypatch.setattr(worker, "_pipeline", boom)
        worker._state.busy = True

        worker._run_pipeline(ConfigData(), None)  # must not raise

        assert worker._state.busy is False


class TestHotkeyLifecycle:
    @pytest.fixture
    def fake_keyboard(self, monkeypatch: pytest.MonkeyPatch) -> dict:
        import sys
        import types

        calls = {"added": [], "removed": [], "hooked": []}

        mod = types.ModuleType("keyboard")
        mod.KEY_DOWN = "down"
        mod.KEY_UP = "up"
        mod.add_hotkey = lambda combo, cb, **kw: (
            calls["added"].append(combo), object(),
        )[1]
        mod.remove_hotkey = lambda handle: calls["removed"].append(handle)
        mod.hook = lambda cb, suppress=False: (
            calls["hooked"].append(cb), lambda: calls["removed"].append("hook"),
        )[1]
        mod.send = lambda combo: None
        monkeypatch.setitem(sys.modules, "keyboard", mod)
        return calls

    @pytest.fixture
    def fresh(self, monkeypatch: pytest.MonkeyPatch) -> FakeOverlay:
        monkeypatch.setattr(worker, "_state", worker._State())
        overlay = FakeOverlay()
        monkeypatch.setattr(worker._state, "overlay", overlay)
        return overlay

    def test_start_registers_the_hotkey(self, fake_keyboard, fresh) -> None:
        worker.start(ConfigData(attach_enabled=True))  # default f2

        assert len(fake_keyboard["hooked"]) == 1  # single key → suppressing hook
        with worker._state.lock:
            assert worker._state.enabled is True

    def test_start_with_only_the_icon_shows_it_but_adds_no_hook(
        self, fake_keyboard, fresh
    ) -> None:
        # The icon is independent of 挂载运行: it can run alone.
        worker.start(ConfigData(attach_enabled=False, attach_ball_enabled=True))

        assert fake_keyboard["added"] == []
        assert fake_keyboard["hooked"] == []
        assert fresh.ball_visible is True
        assert worker.status()["enabled"] is False
        assert worker.status()["icon"] is True

    def test_start_with_both_off_hides_everything(self, fake_keyboard, fresh) -> None:
        worker.start(ConfigData(attach_enabled=False, attach_ball_enabled=False))

        assert fake_keyboard["hooked"] == []
        assert fresh.ball_visible is False
        assert worker.status()["icon"] is False

    def test_start_shows_ball_per_config(self, fake_keyboard, fresh) -> None:
        worker.start(ConfigData(attach_enabled=True, attach_ball_enabled=False))
        assert fresh.ball_visible is False

        worker.start(ConfigData(attach_enabled=True))  # ball on
        assert fresh.ball_visible is True

    def test_start_passes_the_ball_size(self, fake_keyboard, fresh) -> None:
        worker.start(ConfigData(attach_enabled=True, attach_ball_size=56))
        assert fresh.ball_size == 56

        worker.start(ConfigData(attach_enabled=True))  # default 72
        assert fresh.ball_size == 72

    def test_start_passes_the_animation_pack(self, fake_keyboard, fresh) -> None:
        worker.start(ConfigData(attach_enabled=True, attach_ball_pack="orbit"))
        assert fresh.ball_pack == "orbit"

        worker.start(ConfigData(attach_enabled=True))  # default pack
        assert fresh.ball_pack == "fairy-eye"

    def test_start_passes_animation_intensity_and_glitch(
        self, fake_keyboard, fresh
    ) -> None:
        worker.start(ConfigData(
            attach_enabled=True, attach_ball_intensity=0.7,
            attach_ball_glitch=False,
        ))
        assert fresh.ball_intensity == 0.7
        assert fresh.ball_glitch is False

        worker.start(ConfigData(attach_enabled=True))  # defaults
        assert fresh.ball_intensity == 1.0
        assert fresh.ball_glitch is True

    def test_start_passes_mode_and_context_for_the_menu(
        self, fake_keyboard, fresh
    ) -> None:
        worker.start(ConfigData(attach_enabled=True, attach_mode="guide", attach_context="cursor"))
        assert fresh.ball_mode == "guide"
        assert fresh.ball_context == "cursor"

    def test_start_wires_the_config_callback(self, fake_keyboard, fresh) -> None:
        worker.start(ConfigData(attach_enabled=True))
        assert worker._state.overlay.on_ball_config is worker.apply_ball_config
        assert worker._state.overlay.on_quit is worker.quit_from_ball

    def test_stop_hides_the_ball(self, fake_keyboard, fresh) -> None:
        worker.start(ConfigData(attach_enabled=True))
        worker.stop()

        assert fresh.ball_visible is False

    def test_reload_changes_the_hotkey_live(self, fake_keyboard, fresh) -> None:
        worker.reload_config(ConfigData(attach_enabled=True))  # f2 → suppressing hook
        worker.reload_config(ConfigData(attach_enabled=True, attach_hotkey="alt+f2"))  # combo

        assert fake_keyboard["removed"], "old hotkey must be unregistered"
        assert fake_keyboard["added"] == ["alt+f2"]
        assert len(fake_keyboard["hooked"]) == 1  # old hook replaced, new combo added

    def test_reload_turning_off_attach_keeps_the_icon(self, fake_keyboard, fresh) -> None:
        worker.start(ConfigData(attach_enabled=True, attach_ball_enabled=True))
        worker.reload_config(ConfigData(attach_enabled=False, attach_ball_enabled=True))

        assert worker._state.enabled is False
        assert fake_keyboard["removed"], "hook must be torn down"
        assert fresh.ball_visible is True, "the icon is independent"
        assert worker.status()["icon"] is True

    def test_reload_turning_off_the_icon_keeps_the_hook(self, fake_keyboard, fresh) -> None:
        worker.start(ConfigData(attach_enabled=True, attach_ball_enabled=True))
        worker.reload_config(ConfigData(attach_enabled=True, attach_ball_enabled=False))

        assert fake_keyboard["hooked"], "the global hook stays registered"
        assert worker._state.enabled is True
        assert fresh.ball_visible is False, "the icon hides on its own"

    def test_reload_stop_removes_hotkey_and_hides_card(self, fake_keyboard, fresh) -> None:
        worker.reload_config(ConfigData(attach_enabled=True, attach_ball_enabled=True))
        worker.reload_config(ConfigData(attach_enabled=False, attach_ball_enabled=False))

        assert worker._state.enabled is False
        assert fake_keyboard["removed"]
        assert {"type": "close"} in fresh.events

    def test_status_reports_state(self, fake_keyboard, fresh) -> None:
        worker.start(ConfigData(attach_enabled=True, attach_hotkey="f4"))
        info = worker.status()

        assert info == {
            "enabled": True, "icon": True, "hotkey": "f4",
            "busy": False, "overlay": True,
        }

    def test_bad_hotkey_string_does_not_crash(
        self, fake_keyboard, fresh, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import sys

        def bad_hook(cb, suppress=False):
            raise ValueError("must be str")

        sys.modules["keyboard"].hook = bad_hook

        worker.start(ConfigData(attach_enabled=True, attach_hotkey="not a combo"))  # must not raise

        with worker._state.lock:
            assert worker._state.hotkey_handle is None


class TestSuppressingHook:
    """The single-key hook decides per keypress: swallow F2 and capture, or
    pass it through to the NextFrame web UI (站内让位 at the key level)."""

    @pytest.fixture
    def handler(self, monkeypatch: pytest.MonkeyPatch):
        fired = []
        monkeypatch.setattr(worker, "_on_hotkey", lambda: fired.append(1))
        monkeypatch.setattr(worker, "_foreground_is_web", lambda: False)
        return worker._make_hook_handler("f2"), fired

    def test_swallows_f2_and_triggers(self, handler) -> None:
        from types import SimpleNamespace

        h, fired = handler

        assert h(SimpleNamespace(name="f2", event_type="down")) is False
        assert fired == [1]

    def test_passes_through_when_web_ui_is_focused(
        self, handler, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from types import SimpleNamespace

        h, fired = handler
        monkeypatch.setattr(worker, "_foreground_is_web", lambda: True)

        assert h(SimpleNamespace(name="f2", event_type="down")) is True
        assert fired == []

    def test_ignores_other_keys_and_key_up(self, handler) -> None:
        from types import SimpleNamespace

        h, fired = handler

        assert h(SimpleNamespace(name="a", event_type="down")) is True
        assert h(SimpleNamespace(name="f2", event_type="up")) is True
        assert fired == []


class TestApplyBallConfig:
    """The right-click menu's quick-config path: patch → persist → reload."""

    @pytest.fixture
    def fake_keyboard(self, monkeypatch: pytest.MonkeyPatch) -> dict:
        """Same fake as TestHotkeyLifecycle: reload must not touch the real
        global keyboard hook."""
        import sys
        import types

        calls = {"added": [], "removed": [], "hooked": []}

        mod = types.ModuleType("keyboard")
        mod.KEY_DOWN = "down"
        mod.KEY_UP = "up"
        mod.add_hotkey = lambda combo, cb, **kw: (
            calls["added"].append(combo), object(),
        )[1]
        mod.remove_hotkey = lambda handle: calls["removed"].append(handle)
        mod.hook = lambda cb, suppress=False: (
            calls["hooked"].append(cb), lambda: calls["removed"].append("hook"),
        )[1]
        mod.send = lambda combo: None
        monkeypatch.setitem(sys.modules, "keyboard", mod)
        return calls

    @pytest.fixture
    def fresh(self, monkeypatch: pytest.MonkeyPatch) -> FakeOverlay:
        monkeypatch.setattr(worker, "_state", worker._State())
        overlay = FakeOverlay()
        monkeypatch.setattr(worker._state, "overlay", overlay)
        return overlay

    def test_patches_persist_and_hot_reload(
        self, fake_keyboard, fresh, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        saved: dict = {}
        monkeypatch.setattr(
            worker, "load_config", lambda: ConfigData(attach_enabled=True)
        )
        monkeypatch.setattr(worker, "save_config", lambda cfg: saved.update(cfg.model_dump()))

        worker.apply_ball_config({"attach_mode": "guide", "attach_ball_size": 56})

        assert saved["attach_mode"] == "guide"
        assert saved["attach_ball_size"] == 56
        assert saved["attach_hotkey"] == "f2"  # untouched fields ride along
        # reload re-showed the ball with the new values
        assert fresh.ball_mode == "guide"
        assert fresh.ball_size == 56

    def test_untouched_patch_is_a_noop(
        self, fake_keyboard, fresh, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list = []
        monkeypatch.setattr(worker, "load_config", lambda: ConfigData())
        monkeypatch.setattr(worker, "save_config", lambda cfg: calls.append(cfg))

        worker.apply_ball_config({"attach_mode": "hint"})  # already the default

        assert calls == []
        assert fresh.ball_visible is None  # no reload happened

    def test_invalid_patch_is_swallowed(
        self, fake_keyboard, fresh, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list = []
        monkeypatch.setattr(worker, "load_config", lambda: ConfigData())
        monkeypatch.setattr(worker, "save_config", lambda cfg: calls.append(cfg))

        worker.apply_ball_config({"attach_ball_size": 5000})  # out of bounds

        assert calls == []
        assert fresh.ball_visible is None


class TestBallPrivacyActions:
    """悬浮球的隐私动作：关闭挂载（走配置路径）与退出（二次确认后）。"""

    @pytest.fixture
    def fake_keyboard(self, monkeypatch: pytest.MonkeyPatch) -> dict:
        import sys
        import types

        calls = {"added": [], "removed": [], "hooked": []}

        mod = types.ModuleType("keyboard")
        mod.KEY_DOWN = "down"
        mod.KEY_UP = "up"
        mod.add_hotkey = lambda combo, cb, **kw: (
            calls["added"].append(combo), object(),
        )[1]
        mod.remove_hotkey = lambda handle: calls["removed"].append(handle)
        mod.hook = lambda cb, suppress=False: (
            calls["hooked"].append(cb), lambda: calls["removed"].append("hook"),
        )[1]
        mod.send = lambda combo: None
        monkeypatch.setitem(sys.modules, "keyboard", mod)
        return calls

    @pytest.fixture
    def fresh(self, monkeypatch: pytest.MonkeyPatch) -> FakeOverlay:
        monkeypatch.setattr(worker, "_state", worker._State())
        overlay = FakeOverlay()
        monkeypatch.setattr(worker._state, "overlay", overlay)
        return overlay

    def test_disable_attach_via_config_patch_keeps_the_icon(
        self, fake_keyboard, fresh, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """悬浮球菜单「🔒 关闭挂载运行」= apply_ball_config({"attach_enabled": False}):
        persist → hot-reload removes the hook; the independent icon stays."""
        saved: dict = {}
        monkeypatch.setattr(
            worker, "load_config", lambda: ConfigData(attach_enabled=True)
        )
        monkeypatch.setattr(worker, "save_config", lambda cfg: saved.update(cfg.model_dump()))
        worker.start(ConfigData(attach_enabled=True))  # hook live, then turned off

        worker.apply_ball_config({"attach_enabled": False})

        assert saved["attach_enabled"] is False
        with worker._state.lock:
            assert worker._state.enabled is False
        assert fake_keyboard["removed"], "global hook must be torn down"
        assert fresh.ball_visible is True, "the icon is independent and stays"
        assert worker.status()["icon"] is True

    def test_quit_from_ball_schedules_exit(
        self, fake_keyboard, fresh, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        exits: list[float] = []
        monkeypatch.setattr(worker, "_schedule_app_exit", lambda: exits.append(1))

        worker.quit_from_ball()

        assert exits == [1]

    def test_start_wires_the_quit_callback(self, fake_keyboard, fresh) -> None:
        worker.start(ConfigData(attach_enabled=True))
        assert worker._state.overlay.on_quit is worker.quit_from_ball

    def test_start_wires_the_card_close_callback(self, fake_keyboard, fresh) -> None:
        worker.start(ConfigData(attach_enabled=True))
        assert worker._state.overlay.on_close is worker._cancel_from_card


class TestCancel:
    """Dismissing the card (Esc / ✕), clicking the busy ball, or turning the
    feature off aborts the running generation instead of leaving it to burn
    tokens into a hidden window."""

    def test_cancel_without_a_run_is_false(self, overlay) -> None:
        assert worker.cancel_current() is False
        assert worker._state.cancel.is_set() is False

    def test_cancel_marks_a_running_generation(self, overlay) -> None:
        worker._state.busy = True

        assert worker.cancel_current() is True
        assert worker._state.cancel.is_set() is True

    def test_trigger_from_ball_while_busy_cancels_and_hides_the_card(
        self, overlay, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            worker, "load_config",
            lambda: ConfigData(attach_enabled=True, llm_api_key="sk"),
        )
        worker._state.busy = True

        assert worker.trigger_from_ball() == {"status": "cancelled"}
        assert worker._state.cancel.is_set() is True
        assert {"type": "close"} in overlay.events

    def test_trigger_now_still_reports_busy_instead_of_cancelling(
        self, overlay, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            worker, "load_config",
            lambda: ConfigData(attach_enabled=True, llm_api_key="sk"),
        )
        worker._state.busy = True

        assert worker.trigger_now() == {"status": "busy"}
        assert worker._state.cancel.is_set() is False

    def test_pipeline_aborts_before_capturing_when_already_cancelled(
        self, overlay, llm, captured, cfg
    ) -> None:
        worker._state.cancel.set()

        worker._pipeline(cfg, None)

        assert captured["calls"] == 0
        assert overlay.events == []

    def test_cancel_during_the_pre_capture_pause_skips_the_capture(
        self, overlay, llm, captured, cfg, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A cancel landing between the initial check and the capture (ball
        click / feature turned off) must not send capture keystrokes."""

        def cancel_then_stand_aside() -> bool:
            worker._state.cancel.set()
            return False

        monkeypatch.setattr(worker, "should_yield", cancel_then_stand_aside)

        worker._pipeline(cfg, None)

        assert captured["calls"] == 0
        assert overlay.events == []

    def test_cancel_during_capture_suppresses_the_failure_notice(
        self, overlay, llm, cfg, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The ball click that stops a busy run can land while the clipboard
        round-trip is running. If the capture then comes back empty, the
        cancelled run must not pop a "nothing selected" notice."""

        def cancel_during_capture(copy_delay=0.25, backend=None, mode="selection"):
            worker._state.cancel.set()
            return None, mode

        monkeypatch.setattr(worker, "capture_for_mode", cancel_during_capture)

        worker._pipeline(cfg, None)

        assert overlay.events == []
        assert llm.calls == []
        assert worker._state.cancel.is_set() is True

    def test_cancel_mid_stream_stops_reading_and_persists_nothing(
        self, overlay, llm, captured, cfg, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        class CancellingClient(FakeLLMClient):
            async def stream(self, **kw):
                yield LLMChunk(text="夜里")
                worker._state.cancel.set()
                yield LLMChunk(text="落雨")
                yield LLMChunk(done=True, full_text="夜里落雨", full_reasoning="")

        monkeypatch.setattr(worker, "LLMClient", CancellingClient)
        folder = Path(cfg.attach_save_folder)
        before = set(folder.iterdir())

        worker._pipeline(cfg, None)

        assert set(folder.iterdir()) == before, "a cancelled run must not save"
        assert _events_of_type(overlay, "start")  # but it did open the card
        assert not _events_of_type(overlay, "done")
        texts = "".join(e["text"] for e in _events_of_type(overlay, "text"))
        assert texts == "夜里", "the chunk arriving after the cancel is dropped"

    def test_stop_sets_cancel_so_a_hidden_stream_aborts(self, overlay) -> None:
        worker._state.busy = True

        worker.stop()

        assert worker._state.cancel.is_set() is True

    def test_card_close_callback_cancels(self, overlay) -> None:
        worker._state.busy = True

        worker._cancel_from_card()

        assert worker._state.cancel.is_set() is True


class TestIconIndependence:
    """The launcher icon and 挂载运行 are separate features sharing the
    overlay: each can be on without the other."""

    @pytest.fixture
    def fake_keyboard(self, monkeypatch: pytest.MonkeyPatch) -> dict:
        import sys
        import types

        calls = {"added": [], "removed": [], "hooked": []}

        mod = types.ModuleType("keyboard")
        mod.KEY_DOWN = "down"
        mod.KEY_UP = "up"
        mod.add_hotkey = lambda combo, cb, **kw: (
            calls["added"].append(combo), object(),
        )[1]
        mod.remove_hotkey = lambda handle: calls["removed"].append(handle)
        mod.hook = lambda cb, suppress=False: (
            calls["hooked"].append(cb), lambda: calls["removed"].append("hook"),
        )[1]
        mod.send = lambda combo: None
        monkeypatch.setitem(sys.modules, "keyboard", mod)
        return calls

    def test_click_with_attach_off_explains_how_to_enable_it(
        self, overlay, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(worker, "load_config", lambda: ConfigData(
            attach_enabled=False, attach_ball_enabled=True, attach_theme="light",
        ))

        assert worker.trigger_from_ball() == {"status": "disabled"}

        notices = [e for e in overlay.events if e.get("type") == "notice"]
        assert notices and "挂载运行未启用" in notices[0]["message"]
        # No pipeline, no capture: the privacy-sensitive path stays closed.
        assert worker._state.busy is False

    def test_turning_the_icon_off_leaves_the_hook_alone(
        self, overlay, fake_keyboard, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        saved: dict = {}
        monkeypatch.setattr(worker, "load_config", lambda: ConfigData(
            attach_enabled=True, attach_ball_enabled=True,
        ))
        monkeypatch.setattr(worker, "save_config", lambda cfg: saved.update(cfg.model_dump()))
        worker.start(ConfigData(attach_enabled=True, attach_ball_enabled=True))
        assert fake_keyboard["hooked"], "hook is live before the icon hides"

        worker.apply_ball_config({"attach_ball_enabled": False})

        assert saved["attach_ball_enabled"] is False
        assert saved["attach_enabled"] is True
        assert overlay.ball_visible is False
        assert worker.status()["enabled"] is True, "hook keeps running"


class TestWebPredictionSync:
    """In-app (web) hints and drafts drive the icon's busy animation too."""

    def test_web_prediction_flips_the_icon_busy_and_idle(self, overlay) -> None:
        worker.note_web_prediction_start()

        assert overlay.ball_states == ["busy"]
        assert worker.status()["busy"] is True

        worker.note_web_prediction_end()

        assert overlay.ball_states == ["busy", "idle"]
        assert worker.status()["busy"] is False

    def test_overlapping_requests_keep_the_icon_busy_until_the_last_one(
        self, overlay
    ) -> None:
        worker.note_web_prediction_start()
        worker.note_web_prediction_start()
        worker.note_web_prediction_end()

        assert overlay.ball_states == ["busy"], "still one request running"

        worker.note_web_prediction_end()

        assert overlay.ball_states == ["busy", "idle"]

    def test_a_mount_run_and_a_web_request_share_the_busy_state(
        self, overlay, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        worker.note_web_prediction_start()
        worker._state.busy = True
        worker._sync_ball_state()
        worker.note_web_prediction_end()
        assert overlay.ball_states == ["busy"], "pipeline still running"

        worker._state.busy = False
        worker._sync_ball_state()
        assert overlay.ball_states == ["busy", "idle"]

    def test_extra_end_calls_do_not_go_negative(self, overlay) -> None:
        worker.note_web_prediction_end()
        worker.note_web_prediction_end()

        with worker._state.lock:
            assert worker._state.web_predictions == 0
        assert overlay.ball_states == [], "idle → idle emits no event"
