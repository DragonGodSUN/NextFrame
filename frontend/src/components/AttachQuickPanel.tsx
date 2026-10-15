import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { ConfigData } from '@nextframe/shared';
import { getClient } from '../api/client';
import { useApp, useDispatch } from '../context/AppContext';
import './AttachQuickPanel.css';

interface Props {
  open: boolean;
  onClose: () => void;
  /** 「完整设置 →」: close this panel and open the full settings panel. */
  onOpenFullSettings: () => void;
  /** Called after every successful apply so the status bar can refresh. */
  onChanged?: () => void;
}

/**
 * 🪝 挂载运行快捷面板 — popped up straight from the status-bar hook button,
 * no trip to the full settings panel. The whole ConfigData is kept in state
 * (updateConfig PUTs it back verbatim; the masked API key is preserved
 * server-side), while the UI only surfaces the attach fields. Every change
 * applies immediately — PUT /api/config hot-reloads the listener; only
 * *enabling* asks for an inline privacy confirmation, mirroring the
 * settings panel.
 */
export function AttachQuickPanel({ open, onClose, onOpenFullSettings, onChanged }: Props) {
  const { settings } = useApp();
  const { t } = useTranslation();
  const dispatch = useDispatch();
  const [cfg, setCfg] = useState<ConfigData | null>(null);
  const [applying, setApplying] = useState(false);
  // 开启确认（关闭无需确认）：拨到开先停在 pending，点确认才落库。
  const [enablePending, setEnablePending] = useState(false);

  useEffect(() => {
    if (!open) return;
    setEnablePending(false);
    getClient(settings.backendUrl)
      .getConfig()
      .then((resp) => setCfg(resp.config))
      .catch(() => setCfg(null));
  }, [open, settings.backendUrl]);

  if (!open) return null;

  const apply = async (patch: Partial<ConfigData>) => {
    if (!cfg || applying) return;
    const next = { ...cfg, ...patch };
    setCfg(next); // optimistic
    setApplying(true);
    try {
      const resp = await getClient(settings.backendUrl).updateConfig(next);
      setCfg(resp.config);
      onChanged?.();
    } catch {
      dispatch({ type: 'SET_TOAST', payload: '❌ ' + t('attachQuick.applyFailed') });
      setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 4000);
      setCfg(cfg); // revert
    } finally {
      setApplying(false);
    }
  };

  // 挂载热键：与设置面板相同的按键采集。
  const handleHotkeyKeyDown = (e: React.KeyboardEvent) => {
    e.preventDefault();
    const main = e.key === ' ' ? 'space' : e.key.toLowerCase();
    if (['control', 'shift', 'alt', 'meta', 'escape', 'tab', 'enter'].includes(main)) return;
    const parts: string[] = [];
    if (e.ctrlKey) parts.push('ctrl');
    if (e.altKey) parts.push('alt');
    if (e.shiftKey) parts.push('shift');
    parts.push(main);
    apply({ attach_hotkey: parts.join('+') });
  };

  const handleTryIt = async () => {
    try {
      const resp = await fetch(`${settings.backendUrl}/api/attach/trigger`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      });
      const data = await resp.json();
      const key =
        data.status === 'accepted' ? 'settings.attachTestAccepted'
          : data.status === 'busy' ? 'settings.attachTestBusy'
            : data.status === 'disabled' ? 'settings.attachTestDisabled'
              : 'settings.attachTestFailed';
      dispatch({ type: 'SET_TOAST', payload: t(key) });
    } catch {
      dispatch({ type: 'SET_TOAST', payload: t('settings.attachTestFailed') });
    }
    setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 5000);
  };

  const enabled = !!cfg?.attach_enabled;

  return (
    <>
      <div className="nf-aq-backdrop" onClick={onClose} />
      <div className="nf-aq" role="dialog">
        <div className="nf-aq-header">
          <span>🪝 {t('attachQuick.title')}</span>
          <button className="nf-aq-close" onClick={onClose} title={t('confirmModal.cancel')}>✕</button>
        </div>

        <div className="nf-setting-warning">⚠️ {t('settings.attachWarning')}</div>

        {!cfg ? (
          <div className="nf-aq-loading">…</div>
        ) : (
          <>
            {/* 启用 + 开启确认 */}
            <label className="nf-setting-toggle nf-aq-row">
              <input
                type="checkbox"
                checked={enabled}
                onChange={(e) => {
                  if (e.target.checked && !enabled) setEnablePending(true);
                  else apply({ attach_enabled: false });
                }}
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
                style={{ width: 110, cursor: 'pointer', marginTop: 2 }}
              />
            </div>

            {/* 模式 */}
            <div className="nf-aq-row">
              <span className="nf-setting-desc">{t('settings.attachMode')}</span>
              <div style={{ display: 'flex', gap: 0, marginTop: 4 }}>
                {(['hint', 'guide'] as const).map((m, i) => (
                  <button
                    key={m}
                    className={`nf-mode-btn ${cfg.attach_mode === m ? 'active' : ''}`}
                    onClick={() => apply({ attach_mode: m })}
                    style={{
                      flex: 1, textAlign: 'center', fontSize: 12,
                      borderLeft: i > 0 ? 'none' : undefined,
                      borderRadius: i === 0 ? '4px 0 0 4px' : '0 4px 4px 0',
                    }}
                  >
                    {t(`settings.attachMode${m === 'hint' ? 'Hint' : 'Guide'}`)}
                  </button>
                ))}
              </div>
            </div>

            {/* 上下文来源 */}
            <div className="nf-aq-row">
              <span className="nf-setting-desc">{t('settings.attachContext')}</span>
              <div style={{ display: 'flex', gap: 0, marginTop: 4 }}>
                {(['selection', 'cursor', 'document'] as const).map((c, i) => (
                  <button
                    key={c}
                    className={`nf-mode-btn ${cfg.attach_context === c ? 'active' : ''}`}
                    onClick={() => apply({ attach_context: c })}
                    style={{
                      flex: 1, textAlign: 'center', fontSize: 12,
                      borderLeft: i > 0 ? 'none' : undefined,
                      borderRadius: i === 0 ? '4px 0 0 4px' : i === 2 ? '0 4px 4px 0' : 0,
                    }}
                  >
                    {t(`settings.attachContext${c === 'selection' ? 'Selection' : c === 'cursor' ? 'Cursor' : 'Document'}`)}
                  </button>
                ))}
              </div>
            </div>

            {/* 悬浮球 + 大小 */}
            <label className="nf-setting-toggle nf-aq-row">
              <input
                type="checkbox"
                checked={cfg.attach_ball_enabled}
                onChange={(e) => apply({ attach_ball_enabled: e.target.checked })}
              />
              <span>🪝 {t('settings.attachBallEnabled')}</span>
            </label>
            <div style={{ display: 'flex', gap: 0, marginTop: 4 }}>
              {([32, 44, 56] as const).map((s, i) => (
                <button
                  key={s}
                  className={`nf-mode-btn ${cfg.attach_ball_size === s ? 'active' : ''}`}
                  onClick={() => apply({ attach_ball_size: s })}
                  style={{
                    flex: 1, textAlign: 'center', fontSize: 12,
                    borderLeft: i > 0 ? 'none' : undefined,
                    borderRadius: i === 0 ? '4px 0 0 4px' : i === 2 ? '0 4px 4px 0' : 0,
                  }}
                >
                  {t(`settings.attachBallSize${s === 32 ? 'S' : s === 44 ? 'M' : 'L'}`)}
                </button>
              ))}
            </div>

            {/* 配色 */}
            <div className="nf-aq-row">
              <span className="nf-setting-desc">{t('settings.attachTheme')}</span>
              <div style={{ display: 'flex', gap: 0, marginTop: 4 }}>
                {(['dark', 'light'] as const).map((th, i) => (
                  <button
                    key={th}
                    className={`nf-mode-btn ${cfg.attach_theme === th ? 'active' : ''}`}
                    onClick={() => apply({ attach_theme: th })}
                    style={{
                      flex: 1, textAlign: 'center', fontSize: 12,
                      borderLeft: i > 0 ? 'none' : undefined,
                      borderRadius: i === 0 ? '4px 0 0 4px' : '0 4px 4px 0',
                    }}
                  >
                    {t(`settings.attachTheme${th === 'dark' ? 'Dark' : 'Light'}`)}
                  </button>
                ))}
              </div>
            </div>

            <div className="nf-aq-footer">
              <button className="nf-btn nf-btn-cancel" onClick={handleTryIt}>
                {t('settings.attachTest')}
              </button>
              <button
                className="nf-btn nf-btn-primary"
                onClick={() => { onClose(); onOpenFullSettings(); }}
              >
                {t('attachQuick.openFull')}
              </button>
            </div>
          </>
        )}
      </div>
    </>
  );
}
