"""Tests for the /api/attach endpoints, the startup hook and the
config-save → live-reload wiring."""

import pytest
from fastapi import HTTPException

import attach
import attach.worker as worker
import main
from models.config import ConfigData
from routers.attach_router import (
    TriggerRequest,
    attach_cancel,
    attach_packs,
    attach_status,
    attach_trigger,
)


class TestStatusEndpoint:
    async def test_wraps_worker_status(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # The router reads the package-level re-export, so patch there.
        monkeypatch.setattr(
            attach, "status",
            lambda: {"enabled": True, "hotkey": "f2", "busy": False, "overlay": True},
        )

        result = await attach_status()

        assert result["status"] == "ok"
        assert result["enabled"] is True
        assert result["hotkey"] == "f2"


class TestTriggerEndpoint:
    async def test_passes_explicit_context_through(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen: dict = {}
        monkeypatch.setattr(
            attach, "trigger_now", lambda context=None: seen.update(context=context) or {"status": "accepted"}
        )

        result = await attach_trigger(TriggerRequest(context="选中的一段"))

        assert result == {"status": "accepted"}
        assert seen["context"] == "选中的一段"

    async def test_default_body_has_no_context(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen: dict = {}
        monkeypatch.setattr(
            attach, "trigger_now", lambda context=None: seen.update(context=context) or {"status": "busy"}
        )

        result = await attach_trigger(TriggerRequest())

        assert result == {"status": "busy"}
        assert seen["context"] is None


class TestCancelEndpoint:
    async def test_reports_cancelled_when_a_run_was_active(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(attach, "cancel_current", lambda: True)

        assert await attach_cancel() == {"status": "cancelled"}

    async def test_reports_idle_when_nothing_was_running(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(attach, "cancel_current", lambda: False)

        assert await attach_cancel() == {"status": "idle"}


class TestPacksEndpoint:
    async def test_lists_every_registered_pack(self) -> None:
        result = await attach_packs()

        ids = [pack["id"] for pack in result["packs"]]
        assert result["default"] in ids
        assert len(ids) >= 2  # the interface is proven by ≥2 packs
        for pack in result["packs"]:
            assert pack["id"] and pack["label"] and pack["label_en"]


class TestWebPredictionMiddleware:
    """In-app hint/draft requests must drive the launcher icon's busy state,
    including SSE bodies, which only finish when the last frame is sent."""

    @staticmethod
    def _request(path: str):
        from types import SimpleNamespace

        return SimpleNamespace(url=SimpleNamespace(path=path))

    async def test_streaming_prediction_stays_busy_until_the_body_ends(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[str] = []
        monkeypatch.setattr(attach, "note_web_trigger", lambda: calls.append("trigger"))
        monkeypatch.setattr(attach, "note_web_prediction_start", lambda: calls.append("start"))
        monkeypatch.setattr(attach, "note_web_prediction_end", lambda: calls.append("end"))

        async def body():
            yield b"frame-1"
            yield b"frame-2"

        class Response:
            body_iterator = body()

        async def call_next(_request):
            return Response()

        response = await main._note_web_prediction(
            self._request("/api/hint/stream"), call_next
        )
        assert calls == ["trigger", "start"], "busy while the stream is pending"

        frames = [chunk async for chunk in response.body_iterator]
        assert frames == [b"frame-1", b"frame-2"]
        assert calls == ["trigger", "start", "end"]

    async def test_handler_failure_still_releases_the_icon(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[str] = []
        monkeypatch.setattr(attach, "note_web_trigger", lambda: None)
        monkeypatch.setattr(attach, "note_web_prediction_start", lambda: calls.append("start"))
        monkeypatch.setattr(attach, "note_web_prediction_end", lambda: calls.append("end"))

        async def call_next(_request):
            raise RuntimeError("boom")

        with pytest.raises(RuntimeError):
            await main._note_web_prediction(self._request("/api/generate"), call_next)

        assert calls == ["start", "end"]

    async def test_unrelated_paths_are_untouched(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[str] = []
        monkeypatch.setattr(attach, "note_web_trigger", lambda: calls.append("trigger"))
        monkeypatch.setattr(attach, "note_web_prediction_start", lambda: calls.append("start"))

        class Response:
            body_iterator = None

        async def call_next(_request):
            return Response()

        await main._note_web_prediction(self._request("/api/files"), call_next)

        assert calls == []


class TestStartupHook:
    async def test_starts_attach_with_loaded_config(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        started: list[ConfigData] = []
        monkeypatch.setattr(attach, "start", lambda cfg: started.append(cfg))

        await main._start_attach()

        assert len(started) == 1
        assert isinstance(started[0], ConfigData)

    async def test_startup_failure_is_not_fatal(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def boom(cfg):
            raise RuntimeError("no hotkey support")

        monkeypatch.setattr(attach, "start", boom)

        await main._start_attach()  # must not raise


class TestConfigSaveReloadsAttach:
    async def test_update_config_calls_reload(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from routers import config_router

        reloaded: list[ConfigData] = []
        monkeypatch.setattr(attach, "reload_config", lambda cfg: reloaded.append(cfg))
        monkeypatch.setattr(config_router, "save_config", lambda cfg, real_api_key=None: None)
        monkeypatch.setattr(
            config_router, "load_config", lambda: ConfigData(llm_api_key="sk-old")
        )

        cfg = ConfigData(llm_api_key="sk-new", attach_hotkey="f4")
        await config_router.update_config(cfg)

        assert reloaded == [cfg]

    async def test_reload_failure_does_not_break_the_save(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from routers import config_router

        def boom(cfg):
            raise RuntimeError("hook gone")

        monkeypatch.setattr(attach, "reload_config", boom)
        monkeypatch.setattr(config_router, "save_config", lambda cfg, real_api_key=None: None)
        monkeypatch.setattr(
            config_router, "load_config", lambda: ConfigData(llm_api_key="sk-old")
        )

        # A long key so the response's masking is unambiguous.
        resp = await config_router.update_config(ConfigData(llm_api_key="sk-abcdef123456"))

        assert resp.config.llm_api_key == "sk-a****3456"


class TestConfigPatch:
    """The quick panel patches single fields — a stale full-config PUT must
    never re-enable 挂载运行 behind the user's back."""

    async def test_patches_only_the_given_field(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from routers import config_router

        saved: dict = {}
        reloaded: list[ConfigData] = []
        monkeypatch.setattr(
            config_router, "load_config",
            lambda: ConfigData(attach_enabled=True, attach_mode="hint", attach_hotkey="f4"),
        )
        monkeypatch.setattr(
            config_router, "save_config",
            lambda cfg, real_api_key=None: saved.update(cfg.model_dump()),
        )
        monkeypatch.setattr(attach, "reload_config", lambda cfg: reloaded.append(cfg))

        resp = await config_router.patch_config({"attach_mode": "guide"})

        assert saved["attach_mode"] == "guide"
        assert saved["attach_hotkey"] == "f4", "untouched fields must ride along"
        assert saved["attach_enabled"] is True
        assert resp.config.attach_mode == "guide"
        assert reloaded and reloaded[0].attach_mode == "guide"

    async def test_unknown_field_is_rejected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from routers import config_router

        monkeypatch.setattr(config_router, "load_config", lambda: ConfigData())

        with pytest.raises(HTTPException) as exc:
            await config_router.patch_config({"attach_ball_sizes": 44})

        assert exc.value.status_code == 400

    async def test_out_of_bounds_value_is_rejected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from routers import config_router

        monkeypatch.setattr(config_router, "load_config", lambda: ConfigData())

        with pytest.raises(HTTPException) as exc:
            await config_router.patch_config({"attach_ball_size": 5000})

        assert exc.value.status_code == 422

    async def test_expanded_ball_size_range_is_patched(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from routers import config_router

        saved: dict = {}
        monkeypatch.setattr(config_router, "load_config", lambda: ConfigData())
        monkeypatch.setattr(
            config_router, "save_config",
            lambda cfg, real_api_key=None: saved.update(cfg.model_dump()),
        )
        monkeypatch.setattr(attach, "reload_config", lambda cfg: None)

        resp = await config_router.patch_config({"attach_ball_size": 256})

        assert resp.config.attach_ball_size == 256
        assert saved["attach_ball_size"] == 256


class TestMiddlewarePathMatching:
    def test_hint_and_generate_paths_match(self) -> None:
        prefixes = main._HINT_PATH_PREFIXES

        for path in ("/api/hint", "/api/hint/stream", "/api/hint/guidance/memory/stream", "/api/generate/stream"):
            assert path.startswith(prefixes), path

    def test_other_paths_do_not_match(self) -> None:
        prefixes = main._HINT_PATH_PREFIXES

        for path in ("/api/attach/trigger", "/api/files", "/api/health", "/"):
            assert not path.startswith(prefixes), path
