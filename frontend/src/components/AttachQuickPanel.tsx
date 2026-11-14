import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import type { ConfigData } from '@nextframe/shared';
import { getClient } from '../api/client';
import { BALL_MAX_SIZE, BALL_MIN_SIZE, BALL_SIZE_STEP, clampBallSize } from '../api/ballSize';
import { comboFromKeydown } from '../api/hotkey';
import { useApp, useDispatch } from '../context/AppContext';
import './AttachQuickPanel.css';

/** Prediction word count bounds — must match `ConfigData.attach_word_count` (20–500). */
const WORD_MIN_SIZE = 20;
const WORD_MAX_SIZE = 500;
const WORD_STEP = 10;

const clampWordCount = (raw: number): number => {
  const value = Number.isFinite(raw) ? raw : 100;
  return Math.min(WORD_MAX_SIZE, Math.max(WORD_MIN_SIZE, Math.round(value / WORD_STEP) * WORD_STEP));
};

interface Props {
  open: boolean;
  onClose: () => void;
  /**
   * 「完整设置 →」: close this panel and open the full settings panel.
   * Passes `'attach'` so the settings panel scrolls to (and flashes) the
   * 挂载运行 section instead of opening at the top.
   */
  onOpenFullSettings: (section?: 'attach') => void;
  /** Called after every successful apply so the status bar can refresh. */
  onChanged?: () => void;
}

/**
 * 🪝 挂载运行快捷面板 — popped up straight from the status-bar hook button,
 * no trip to the full settings panel. Every change is applied immediately as
 * a **partial** PATCH: only the field that was touched is written, so a
 * change made elsewhere in the meantime (e.g. 「🔒 关闭挂载运行」 from the
 * ball) can never be reverted by a stale snapshot — which mattered most for
 * `attach_enabled`, where a stale PUT could silently re-arm the global
 * hotkey.
 *
 * Rendered through a portal into document.body: the status bar has
 * `backdrop-filter`, which would otherwise become the containing block and
 * stacking context for a `position: fixed` child, trapping the panel inside
 * the 26px bar.
 */
export function AttachQuickPanel({ open, onClose, onOpenFullSettings, onChanged }: Props) {
  const { settings } = useApp();
  const { t, i18n } = useTranslation();
  const dispatch = useDispatch();
  const [cfg, setCfg] = useState<ConfigData | null>(null);
  const [packs, setPacks] = useState<Array<{ id: string; label: string; label_en: string }>>([]);
  const [loadError, setLoadError] = useState(false);
  // 开启确认（关闭无需确认）：拨到开先停在 pending，点确认才落库。
  const [enablePending, setEnablePending] = useState(false);
  // Icon diameter draft: dragging the range thumb updates only this value, so
  // one gesture results in one PATCH (committed on release / blur / keys).
  const [sizeDraft, setSizeDraft] = useState<number>(clampBallSize(72));
  // Same draft pattern for the prediction word count (server validates 20–500).
  const [wordDraft, setWordDraft] = useState<number>(clampWordCount(100));

  const closeBtnRef = useRef<HTMLButtonElement | null>(null);
  const toastTimer = useRef<number | null>(null);
  // Applies are serialised so two fast clicks cannot race each other's PATCH.
  const applyChain = useRef<Promise<void>>(Promise.resolve());

  const toast = (message: string) => {
    dispatch({ type: 'SET_TOAST', payload: message });
    if (toastTimer.current !== null) window.clearTimeout(toastTimer.current);
    // Replace the previous timer: an older toast must not wipe a newer one.
    toastTimer.current = window.setTimeout(
      () => dispatch({ type: 'SET_TOAST', payload: null }),
      4000,
    );
  };

  useEffect(() => () => {
    if (toastTimer.current !== null) window.clearTimeout(toastTimer.current);
  }, []);

  const reload = () => {
    setCfg(null);
    setLoadError(false);
    getClient(settings.backendUrl)
      .getConfig()
      .then((resp) => setCfg(resp.config))
      .catch(() => setLoadError(true));
  };

  useEffect(() => {
    if (!open) return;
    // Reset first: showing the previous session's values while the GET is in
    // flight made the panel look like it had already loaded.
    setCfg(null);
    setLoadError(false);
    setEnablePending(false);
    let cancelled = false;
    closeBtnRef.current?.focus();
    getClient(settings.backendUrl)
      .getConfig()
      .then((resp) => { if (!cancelled) setCfg(resp.config); })
      .catch(() => { if (!cancelled) setLoadError(true); });
    // Animation packs are discovered from the backend registry, so a new pack
    // appears here without any frontend change.
    getClient(settings.backendUrl)
      .getAttachPacks()
      .then((resp) => { if (!cancelled) setPacks(resp.packs); })
      .catch(() => { if (!cancelled) setPacks([]); });
    return () => { cancelled = true; };
  }, [open, settings.backendUrl]);

  // Keep the slider drafts in sync with the server value (panel open / apply).
  useEffect(() => {
    if (cfg) {
      setSizeDraft(clampBallSize(cfg.attach_ball_size));
      setWordDraft(clampWordCount(cfg.attach_word_count ?? 100));
    }
  }, [cfg]);

  useEffect(() => {
    if (!open) return;
    // Capture phase, so Esc closes the panel before the app's own Esc handler
    // (focus mode) reacts behind it.
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        onClose();
      }
    };
    document.addEventListener('keydown', onKeyDown, true);
    return () => document.removeEventListener('keydown', onKeyDown, true);
  }, [open, onClose]);

  if (!open) return null;

  const apply = (patch: Partial<ConfigData>) => {
    // Optimistic: the control answers the click immediately. A failure is
    // reported and the state is re-read from the server below.
    setCfg((prev) => (prev ? { ...prev, ...patch } : prev));
    applyChain.current = applyChain.current.then(async () => {
      try {
        await getClient(settings.backendUrl).patchConfig(patch);
        onChanged?.();
      } catch {
        toast(t('attachQuick.applyFailed'));
        try {
          const resp = await getClient(settings.backendUrl).getConfig();
          setCfg(resp.config);
        } catch { /* keep the optimistic state */ }
      }
    });
  };

  // 挂载热键：与设置面板相同的按键采集。
  const handleHotkeyKeyDown = (e: React.KeyboardEvent) => {
    e.preventDefault();
    e.stopPropagation();
    const combo = comboFromKeydown(e);
    if (combo) apply({ attach_hotkey: combo });
  };

  const handleTryIt = async () => {
    if (!enabled) return;
    try {
      const resp = await fetch(`${settings.backendUrl}/api/attach/trigger`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        // A deterministic sample context makes 「试一下」 actually show a card
        // from inside the app — a live clipboard capture would grab from this
        // very window and normally come back empty.
        body: JSON.stringify({ context: t('attachQuick.demoContext') }),
      });
      if (!resp.ok) throw new Error(String(resp.status));
      const data = await resp.json();
      const key =
        data.status === 'accepted' ? 'settings.attachTestAccepted'
          : data.status === 'busy' ? 'settings.attachTestBusy'
            : data.status === 'disabled' ? 'settings.attachTestDisabled'
              : 'settings.attachTestFailed';
      toast(t(key));
    } catch {
      toast(t('settings.attachTestFailed'));
    }
  };

  const enabled = !!cfg?.attach_enabled;

  const commitSize = (raw: string) => {
    if (!cfg) return;
    const size = clampBallSize(Number(raw));
    setSizeDraft(size);
    if (size !== cfg.attach_ball_size) apply({ attach_ball_size: size });
  };

  const commitWordCount = (raw: string) => {
    if (!cfg) return;
    const count = clampWordCount(Number(raw));
    setWordDraft(count);
    if (count !== cfg.attach_word_count) apply({ attach_word_count: count });
  };

  const handleEnableToggle = (checked: boolean) => {
    if (checked && !enabled) setEnablePending(true);
    else {
      setEnablePending(false);
      apply({ attach_enabled: false });
    }
  };

  const panel = (
    <div className="nf-aq-root">
      <div className="nf-aq-backdrop" onClick={onClose} />
      <div
        className="nf-aq"
        role="dialog"
        aria-modal="true"
        aria-labelledby="nf-aq-title"
      >
        <div className="nf-aq-header">
          <span id="nf-aq-title">🪝 {t('attachQuick.title')}</span>
          <button
            ref={closeBtnRef}
            className="nf-aq-close"
            onClick={onClose}
            aria-label={t('attachQuick.close')}
            title={t('attachQuick.close')}
          >
            ✕
          </button>
        </div>

        <div className="nf-setting-warning">⚠️ {t('settings.attachWarning')}</div>

        {loadError ? (
          <div className="nf-aq-loading nf-aq-error">
            {t('attachQuick.loadFailed')}
            <button className="nf-btn nf-btn-cancel" onClick={reload} style={{ marginTop: 8 }}>
              {t('attachQuick.retry')}
            </button>
          </div>
        ) : !cfg ? (
          <div className="nf-aq-loading">…</div>
        ) : (
          <>
            {/* 启用 + 开启确认 */}
            <label className="nf-setting-toggle nf-aq-row">
              <input
                type="checkbox"
                checked={enabled}
                onChange={(e) => handleEnableToggle(e.target.checked)}
              />
              <span>{t('settings.attachEnabled')}</span>
            </label>
            {enablePending && (
              <div className="nf-aq-confirm">
                <span className="nf-setting-desc">{t('settings.attachEnableBody')}</span>
                <div className="nf-btn-row" style={{ marginTop: 8 }}>
                  <button className="nf-btn nf-btn-cancel" onClick={() => setEnablePending(false)}>
                    {t('confirmModal.cancel')}
                  </button>
                  <button
                    className="nf-btn nf-btn-confirm"
                    onClick={() => { setEnablePending(false); apply({ attach_enabled: true }); }}
                  >
                    ✅ {t('settings.attachEnableConfirm')}
                  </button>
                </div>
              </div>
            )}

            {/* 热键 */}
            <div className="nf-aq-row">
              <span className="nf-setting-desc">{t('settings.attachHotkey')}</span>
              <input
                type="text"
                className="nf-setting-input"
                value={cfg.attach_hotkey}
                onKeyDown={handleHotkeyKeyDown}
                onChange={() => { /* 按键采集，不做文本输入 */ }}
                readOnly
                placeholder="f2"
                aria-label={t('settings.attachHotkey')}
                title={t('settings.attachHotkeyDesc')}
                style={{ width: 110, cursor: 'pointer', marginTop: 2 }}
              />
            </div>

            {/* 模式 */}
            <div className="nf-aq-row">
              <span className="nf-setting-desc">{t('settings.attachMode')}</span>
              <div className="nf-aq-seg">
                {(['hint', 'guide'] as const).map((m) => (
                  <button
                    key={m}
                    className={cfg.attach_mode === m ? 'active' : ''}
                    onClick={() => apply({ attach_mode: m })}
                  >
                    {t(`settings.attachMode${m === 'hint' ? 'Hint' : 'Guide'}`)}
                  </button>
                ))}
              </div>
            </div>

            {/* 上下文来源 */}
            <div className="nf-aq-row">
              <span className="nf-setting-desc">{t('settings.attachContext')}</span>
              <div className="nf-aq-seg">
                {(['selection', 'cursor', 'document'] as const).map((c) => (
                  <button
                    key={c}
                    className={cfg.attach_context === c ? 'active' : ''}
                    onClick={() => apply({ attach_context: c })}
                  >
                    {t(`settings.attachContext${c === 'selection' ? 'Selection' : c === 'cursor' ? 'Cursor' : 'Document'}`)}
                  </button>
                ))}
              </div>
            </div>

            {/* 预测字数：与设置面板同款滑杆，一次手势一次 PATCH */}
            <div className="nf-aq-row">
              <div className="nf-aq-size-head">
                <span className="nf-setting-desc">{t('settings.attachWordCount')}</span>
                <span className="nf-aq-size-value">{wordDraft} {t('attachQuick.wordUnit')}</span>
              </div>
              <input
                type="range"
                className="nf-aq-range"
                min={WORD_MIN_SIZE}
                max={WORD_MAX_SIZE}
                step={WORD_STEP}
                value={wordDraft}
                aria-label={t('settings.attachWordCount')}
                aria-valuetext={`${wordDraft} ${t('attachQuick.wordUnit')}`}
                onChange={(e) => setWordDraft(clampWordCount(Number(e.target.value)))}
                onPointerUp={(e) => commitWordCount((e.target as HTMLInputElement).value)}
                onKeyUp={(e) => {
                  if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown',
                    'Home', 'End', 'PageUp', 'PageDown'].includes(e.key)) {
                    commitWordCount((e.target as HTMLInputElement).value);
                  }
                }}
                onBlur={(e) => commitWordCount((e.target as HTMLInputElement).value)}
              />
            </div>

            {/* 保存目标提示：预测记录落在哪，完整设置里可指定项目 */}
            <span className="nf-setting-desc nf-aq-save-hint">
              📝 {cfg.attach_save_folder
                ? t('attachQuick.saveTargetOn', {
                  project: cfg.attach_save_folder.split(/[\\/]/).pop() || cfg.attach_save_folder,
                })
                : t('attachQuick.saveTargetOff')}
            </span>

            {/* 悬浮图标 + 大小（图标独立于挂载运行） */}
            <label className="nf-setting-toggle nf-aq-row">
              <input
                type="checkbox"
                checked={cfg.attach_ball_enabled}
                onChange={(e) => apply({ attach_ball_enabled: e.target.checked })}
              />
              <span>🐟 {t('settings.attachBallEnabled')}</span>
            </label>
            <span className="nf-setting-desc">{t('settings.attachBallIndependent')}</span>
            <div className="nf-aq-row">
              <div className="nf-aq-size-head">
                <span className="nf-setting-desc">{t('settings.attachBallSize')}</span>
                <span className="nf-aq-size-value">{sizeDraft} px</span>
              </div>
              <input
                type="range"
                className="nf-aq-range"
                min={BALL_MIN_SIZE}
                max={BALL_MAX_SIZE}
                step={BALL_SIZE_STEP}
                value={sizeDraft}
                aria-label={t('settings.attachBallSize')}
                aria-valuetext={`${sizeDraft} px`}
                onChange={(e) => setSizeDraft(clampBallSize(Number(e.target.value)))}
                onPointerUp={(e) => commitSize((e.target as HTMLInputElement).value)}
                onKeyUp={(e) => {
                  if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown',
                    'Home', 'End', 'PageUp', 'PageDown'].includes(e.key)) {
                    commitSize((e.target as HTMLInputElement).value);
                  }
                }}
                onBlur={(e) => commitSize((e.target as HTMLInputElement).value)}
              />
            </div>

            {/* 动画模组：来自后端注册表，新增模组无需改前端 */}
            {packs.length > 0 && (
              <div className="nf-aq-row">
                <span className="nf-setting-desc">{t('settings.attachBallPack')}</span>
                <div className="nf-aq-seg">
                  {packs.map((pack) => (
                    <button
                      key={pack.id}
                      className={cfg.attach_ball_pack === pack.id ? 'active' : ''}
                      onClick={() => apply({ attach_ball_pack: pack.id })}
                    >
                      {i18n.language.startsWith('en') ? pack.label_en : pack.label}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* 配色 */}
            <div className="nf-aq-row">
              <span className="nf-setting-desc">{t('settings.attachTheme')}</span>
              <div className="nf-aq-seg">
                {(['dark', 'light'] as const).map((th) => (
                  <button
                    key={th}
                    className={cfg.attach_theme === th ? 'active' : ''}
                    onClick={() => apply({ attach_theme: th })}
                  >
                    {t(`settings.attachTheme${th === 'dark' ? 'Dark' : 'Light'}`)}
                  </button>
                ))}
              </div>
            </div>

            <div className="nf-aq-footer">
              <button
                className="nf-btn nf-btn-cancel"
                onClick={handleTryIt}
                disabled={!enabled}
                title={enabled ? undefined : t('settings.attachTestDisabled')}
              >
                {t('settings.attachTest')}
              </button>
              <button
                className="nf-btn nf-btn-primary"
                onClick={() => { onClose(); onOpenFullSettings('attach'); }}
              >
                {t('attachQuick.openFull')}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );

  return createPortal(panel, document.body);
}
