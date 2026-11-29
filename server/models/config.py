"""Pydantic models for configuration."""

import os
from pydantic import BaseModel, Field


class ConfigData(BaseModel):
    """Persistent configuration stored in ~/.nextframe/config.json."""

    # ── Draft settings ──
    draft_word_count: int = Field(default=3000, ge=500, le=10000)
    temperature: float = Field(default=1.2, ge=0.0, le=2.0)
    show_confirm: bool = Field(default=True)
    backend_port: int = Field(default=8001, ge=1024, le=65535)

    # ── LLM settings ──
    llm_api_url: str = Field(
        default="https://api.deepseek.com/v1/chat/completions"
    )
    llm_api_key: str = Field(default="")
    llm_model: str = Field(default="deepseek-chat")

    # ── Token estimation ──
    # Ratio of tokens per Chinese character (varies by tokenizer):
    #   DeepSeek ≈ 0.6, OpenAI (cl100k_base) ≈ 0.3–0.4, most others ≈ 0.5–0.7
    token_ratio: float = Field(default=0.6, ge=0.2, le=2.0)

    # ── URL auto-complete ──
    auto_complete_url: bool = Field(default=True)

    # ── DeepSeek thinking mode ──
    # When enabled, the model uses chain-of-thought reasoning before answering.
    # Applies to deepseek-v4-flash/pro (thinking mode) and deepseek-reasoner.
    # Temperature / top_p are silently ignored in thinking mode.
    thinking_enabled: bool = Field(default=False)
    # Reasoning effort: "low" | "medium" | "high" | "max"
    # low/medium silently map to high; xhigh maps to max.
    reasoning_effort: str = Field(default="high")

    # ── Token budget ──
    # Hint-mode max_tokens per API call. Default 2048.
    # DeepSeek V4 supports up to 384K output tokens.
    llm_max_tokens: int = Field(default=2048)
    # Draft-mode max_tokens per API call. Default 8192.
    llm_draft_max_tokens: int = Field(default=8192)

    # ── 挂载运行 (attach): system-wide prediction in any document tool ──
    # A global hotkey (default F2) captures the selected text in whatever
    # editor the user is in and streams a read-only prediction card.
    # OFF by default: it hooks a system-wide key and touches the clipboard —
    # enabling it is an explicit, confirmed user decision (设置面板有隐私警告
    # + 开启确认，悬浮球菜单也可随时关闭).
    attach_enabled: bool = Field(default=False)
    # keyboard-library combo string: "f2", "alt+f2", "ctrl+shift+space"…
    attach_hotkey: str = Field(default="f2")
    # "hint" (续写提示) or "guide" (写作建议)
    attach_mode: str = Field(default="hint")
    attach_word_count: int = Field(default=100, ge=20, le=500)
    attach_temperature: float = Field(default=1.2, ge=0.0, le=2.0)
    # Seconds to wait after the simulated Ctrl+C before reading the clipboard.
    attach_copy_delay: float = Field(default=0.25, ge=0.05, le=2.0)
    # Project folder the records go to ("" = do not save).
    attach_save_folder: str = Field(default="")
    # Floating card palette: "dark" (Catppuccin Mocha) or "light" (Latte).
    attach_theme: str = Field(default="dark")
    # Floating ball launcher: a small always-on-top icon; click = predict.
    attach_ball_enabled: bool = Field(default=True)
    # Icon diameter in px (32–256). The web panels expose the whole range as a
    # slider; the ball's wheel/menu offer 40/56/72/96/128/160/192/256 presets.
    attach_ball_size: int = Field(default=72, ge=32, le=256)
    # Animation pack id (see attach.packs). Unknown ids fall back to the
    # default pack at paint time instead of breaking the launcher.
    attach_ball_pack: str = Field(default="fairy-eye")
    # Icon animation intensity (0.4×–1.6×): scales the animation clock and the
    # amplitude of glitch/flash effects, so every cycle stays in sync.
    attach_ball_intensity: float = Field(default=1.0, ge=0.4, le=1.6)
    # Draw fault/glitch effects (threads / blocks, state-transition bursts).
    # Packs that do not draw faults ignore it; Fairy Eye stops glitching.
    attach_ball_glitch: bool = Field(default=True)
    # Icon renderer: "auto" (true-alpha Win32 layered window when available)
    # or "tk" (the 0.3.7 colour-key renderer). Unknown values read as "auto".
    attach_ball_renderer: str = Field(default="auto")
    # Halo glow strength (0–2×, default 1×): scales the background glow field
    # and the rim glow of the RGBA renderer. 0 = no glow at all. The Tk
    # fallback ignores it (no alpha to glow with).
    attach_ball_glow: float = Field(default=1.0, ge=0.0, le=2.0)
    # Context source: "selection" (选中文本, default) or "document"
    # (当前文档全文 via Ctrl+A — the selection is collapsed to the doc end
    # afterwards so a stray keystroke cannot wipe it).
    attach_context: str = Field(default="selection")
    # Scrap bin (废纸篓): when no save folder is configured, predictions land
    # here instead of being lost. Capacity prunes oldest records.
    attach_scrap_enabled: bool = Field(default=True)
    attach_scrap_capacity: int = Field(default=100, ge=1, le=1000)
    # Tail cap (chars) on the context an attach prediction sends to the LLM —
    # the tail nearest the caret is what the continuation hangs off.
    # 0 = send the captured prefix in full (default, matching the web side,
    # whose hintContextLimit is the per-project frontend counterpart).
    attach_context_chars: int = Field(default=0, ge=0, le=1000000)
    # Event tree (事件树): tail cap (chars) on the main-axis event summaries
    # fed to the LLM when speculating future branches. 0 = send in full.
    event_tree_context_chars: int = Field(default=6000, ge=0, le=200000)

    @classmethod
    def with_env_key(cls) -> "ConfigData":
        """Create with API key from environment if not set.
        
        Checks multiple env vars so non-DeepSeek users can use their
        provider's standard variable (e.g. OPENAI_API_KEY).
        """
        cfg = cls()
        if not cfg.llm_api_key:
            for var in ("DEEPSEEK_API_KEY", "OPENAI_API_KEY", "LLM_API_KEY"):
                env_key = os.getenv(var, "")
                if env_key:
                    cfg.llm_api_key = env_key
                    break
        return cfg


class ConfigResponse(BaseModel):
    config: ConfigData
    status: str = "ok"

    @classmethod
    def from_config(cls, data: ConfigData) -> "ConfigResponse":
        """Create response with API key masked."""
        masked = data.model_copy()
        if masked.llm_api_key:
            # Show only first 4 and last 4 chars
            key = masked.llm_api_key
            if len(key) > 8:
                masked.llm_api_key = key[:4] + "****" + key[-4:]
            else:
                masked.llm_api_key = "****"
        return cls(config=masked, status="ok")
