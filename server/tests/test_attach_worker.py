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

    def ensure_started(self) -> bool:
        return True

    def show(self, event: dict) -> None:
        self.events.append(event)

    def close(self) -> None:
        self.events.append({"type": "close"})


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
        LLMChunk(done=True, full_text="夜里落雨", full_reasoning="想想"),
    ]
    FakeLLMClient.calls = []
    FakeLLMClient.error = None
    monkeypatch.setattr(worker, "LLMClient", FakeLLMClient)
    return FakeLLMClient


@pytest.fixture
def captured(monkeypatch: pytest.MonkeyPatch):
    holder = {"text": "她在门后停了下来", "calls": 0}

    def fake_capture(copy_delay=0.25, backend=None):
        holder["calls"] += 1
        return holder["text"]

    monkeypatch.setattr(worker, "capture_selection", fake_capture)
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

    def test_hint_prompt_and_budget(self, overlay, llm, captured, cfg) -> None:
        worker._pipeline(cfg, None)

        call = llm.calls[0]
        assert "续写" in call["system"]
        assert "100" in call["system"]
        assert call["temperature"] == cfg.attach_temperature
        assert call["max_tokens"] == cfg.llm_max_tokens  # thinking off → no multiplier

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

    def test_context_trimmed_to_last_4000_chars(self, overlay, llm, captured, cfg) -> None:
        captured["text"] = "前" * 5000

        worker._pipeline(cfg, None)

        assert len(llm.calls[0]["user"]) == 4000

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


class TestRecordSaving:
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

    def test_no_record_without_save_folder(self, overlay, llm, captured, cfg) -> None:
        cfg.attach_save_folder = ""

        worker._pipeline(cfg, None)

        assert _events_of_type(overlay, "saved") == []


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
            worker, "load_config", lambda: ConfigData(llm_api_key="sk")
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


class TestRunPipelineAlwaysReleasesBusy:
    def test_busy_released_after_success(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(worker, "_state", worker._State())
        monkeypatch.setattr(worker, "_pipeline", lambda cfg, ctx: None)  # instant success
        worker._state.busy = True

        worker._run_pipeline(ConfigData(), None)

        assert worker._state.busy is False

    def test_busy_released_after_crash(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(worker, "_state", worker._State())

        def boom(cfg, ctx):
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

        calls = {"added": [], "removed": []}

        mod = types.ModuleType("keyboard")
        mod.add_hotkey = lambda combo, cb, **kw: (
            calls["added"].append(combo), object(),
        )[1]
        mod.remove_hotkey = lambda handle: calls["removed"].append(handle)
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
        worker.start(ConfigData())  # default f2, enabled

        assert fake_keyboard["added"] == ["f2"]
        with worker._state.lock:
            assert worker._state.enabled is True

    def test_start_disabled_is_a_noop(self, fake_keyboard, fresh) -> None:
        worker.start(ConfigData(attach_enabled=False))

        assert fake_keyboard["added"] == []

    def test_reload_changes_the_hotkey_live(self, fake_keyboard, fresh) -> None:
        worker.reload_config(ConfigData())  # f2
        worker.reload_config(ConfigData(attach_hotkey="alt+f2"))

        assert fake_keyboard["removed"], "old hotkey must be unregistered"
        assert fake_keyboard["added"] == ["f2", "alt+f2"]

    def test_reload_stop_removes_hotkey_and_hides_card(self, fake_keyboard, fresh) -> None:
        worker.reload_config(ConfigData())
        worker.reload_config(ConfigData(attach_enabled=False))

        assert worker._state.enabled is False
        assert fake_keyboard["removed"]
        assert {"type": "close"} in fresh.events

    def test_status_reports_state(self, fake_keyboard, fresh) -> None:
        worker.start(ConfigData(attach_hotkey="f4"))
        info = worker.status()

        assert info == {"enabled": True, "hotkey": "f4", "busy": False, "overlay": True}

    def test_bad_hotkey_string_does_not_crash(
        self, fake_keyboard, fresh, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import sys

        def bad_add(combo, cb, **kw):
            raise ValueError("must be str")

        sys.modules["keyboard"].add_hotkey = bad_add

        worker.start(ConfigData(attach_hotkey="not a combo"))  # must not raise

        with worker._state.lock:
            assert worker._state.hotkey_handle is None
