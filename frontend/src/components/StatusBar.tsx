import { useState, useEffect, useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { getClient } from '../api/client';
import { useApp, useDispatch } from '../context/AppContext';
import { AttachQuickPanel } from './AttachQuickPanel';
import './StatusBar.css';

interface Props {
  /**
   * Open the full settings panel. `section` comes from the 🪝 quick panel's
   * 「完整设置 →」 (which wants the attach block in view); plain ⚙️ clicks
   * pass nothing and the panel opens at the top.
   */
  onSettingsOpen: (section?: 'attach') => void;
  onSetupOpen: () => void;
  onMonitorOpen: () => void;
}

export function StatusBar({ onSettingsOpen, onSetupOpen, onMonitorOpen }: Props) {
  const { settings, generating, theme } = useApp();
  const { t, i18n } = useTranslation();
  const dispatch = useDispatch();
  const [backendOk, setBackendOk] = useState<boolean | null>(null);
  const [backendPid, setBackendPid] = useState<number | null>(null);
  const [restarting, setRestarting] = useState(false);
  const [quitArmed, setQuitArmed] = useState(false);
  const [quit, setQuit] = useState(false);
  // 挂载运行 (attach) listener state, refreshed alongside the health poll.
  const [attachEnabled, setAttachEnabled] = useState(false);
  const [attachHotkey, setAttachHotkey] = useState('');
  // Independent launcher icon state (can stay on with the hook off).
  const [attachIcon, setAttachIcon] = useState(false);
  // 🪝 点击直接弹出快捷配置面板（不再跳转完整设置）。
  const [attachQuickOpen, setAttachQuickOpen] = useState(false);

  const checkHealth = useCallback(async () => {
    try {
      const resp = await getClient(settings.backendUrl).health();
      setBackendOk(true);
      setBackendPid((resp as any).pid ?? null);
      return true;
    } catch {
      setBackendOk(false);
      return false;
    }
  }, [settings.backendUrl]);

  const checkAttach = useCallback(async () => {
    try {
      const resp = await fetch(`${settings.backendUrl}/api/attach/status`);
      if (!resp.ok) return; // keep the last known state on a transient failure
      const data = await resp.json();
      setAttachEnabled(!!data.enabled);
      setAttachHotkey(data.hotkey || '');
      setAttachIcon(!!data.icon);
    } catch {
      // Backend unreachable: the indicator keeps its last known state instead
      // of claiming the feature is off while a global hook may still be live.
    }
  }, [settings.backendUrl]);

  useEffect(() => {
    checkHealth();
    checkAttach();
    // Backend liveness keeps a slow poll; attach state does not. The hook and
    // the icon can be toggled from the floating ball outside the browser —
    // and the moment the user looks back here is exactly when focus fires,
    // so a 15s poll mostly burned requests while still lagging behind.
    const interval = setInterval(checkHealth, 15000);
    const refresh = () => {
      if (document.visibilityState === 'hidden') return;
      checkHealth();
      checkAttach();
    };
    window.addEventListener('focus', refresh);
    document.addEventListener('visibilitychange', refresh);
    return () => {
      clearInterval(interval);
      window.removeEventListener('focus', refresh);
      document.removeEventListener('visibilitychange', refresh);
    };
  }, [checkHealth, checkAttach]);

  const checkHealthWithPid = async (): Promise<number | null> => {
    try {
      const resp = await fetch(`${settings.backendUrl}/api/health`);
      const data = await resp.json();
      setBackendOk(true);
      return (data as any).pid ?? null;
    } catch {
      setBackendOk(false);
      return null;
    }
  };

  const handleRestart = async () => {
    if (restarting) return;
    setRestarting(true);
    setBackendOk(null);
    try {
      await fetch(`${settings.backendUrl}/api/shutdown`, { method: 'POST' });
    } catch { /* expected — server goes down */ }

    // Poll until backend comes back
    for (let i = 0; i < 30; i++) {
      await new Promise((r) => setTimeout(r, 1000));
      const newPid = await checkHealthWithPid();
      if (newPid && newPid !== backendPid) {
        setBackendPid(newPid);
        break;
      }
    }
    setRestarting(false);
  };

  /**
   * Stop the backend for good. A windowed build has no window of its own, so
   * this is the only discoverable way out — hence the two-step arm/confirm,
   * which avoids a modal while still preventing a stray click from killing it.
   */
  const handleQuit = async () => {
    if (!quitArmed) {
      setQuitArmed(true);
      setTimeout(() => setQuitArmed(false), 4000);
      return;
    }
    try {
      await fetch(`${settings.backendUrl}/api/quit`, { method: 'POST' });
    } catch { /* expected — the server is going away */ }
    setQuit(true);
  };

  const toggleTheme = () => dispatch({ type: 'THEME_TOGGLE' });
  const toggleLang = () => {
    const next = i18n.language === 'zh-CN' ? 'en' : 'zh-CN';
    i18n.changeLanguage(next);
    localStorage.setItem('nextframe-lang', next);
  };

  return (
    <div className="nf-statusbar">
      <div className="nf-statusbar-left">
        <span
          className={`nf-status-dot ${restarting ? 'nf-status-checking' : backendOk === null ? 'nf-status-checking' : backendOk ? 'nf-status-ok' : 'nf-status-err'}`}
        />
        <span className="nf-status-text">
          {restarting ? t('statusBar.restarting') : backendOk === null ? t('statusBar.checking') : backendOk ? t('statusBar.connected') : t('statusBar.disconnected')}
        </span>
        {generating && (
          <button className="nf-status-generating" onClick={onMonitorOpen} title={t('draftMonitor.title')}>
            ⏳ {t('statusBar.generating')}
          </button>
        )}
      </div>

      <div className="nf-statusbar-right">
        {/* 挂载运行 (attach) — always present: dimmed while the hook is off,
            lit while listening; the fish shows the icon runs on its own.
            Either way it pops the quick panel. */}
        {backendOk && (
          <button
            className={`nf-status-btn ${attachEnabled || attachIcon ? '' : 'nf-attach-off'}`}
            onClick={() => setAttachQuickOpen(true)}
            aria-label={attachEnabled ? t('statusBar.attachOn', { hotkey: attachHotkey ? attachHotkey.toUpperCase() : '—' }) : t('statusBar.attachOff')}
            aria-pressed={attachEnabled}
            title={
              (attachEnabled
                ? t('statusBar.attachOn', { hotkey: attachHotkey ? attachHotkey.toUpperCase() : '—' })
                : t('statusBar.attachOff'))
              + ' · ' + (attachIcon ? t('statusBar.iconShown') : t('statusBar.iconHidden'))
            }
          >
            {attachEnabled ? '🪝' : attachIcon ? '🐟' : '🪝'}
          </button>
        )}
        {/* Restart backend */}
        {backendOk && (
          <button
            className="nf-status-btn"
            onClick={handleRestart}
            title={t('statusBar.restart')}
            disabled={restarting}
          >
            🔄
          </button>
        )}
        <button
          className={`nf-status-btn ${theme === 'light' ? 'active' : ''}`}
          onClick={toggleTheme}
          title={theme === 'dark' ? t('statusBar.themeLight') : t('statusBar.themeDark')}
        >
          {theme === 'dark' ? '☀️' : '🌙'}
        </button>
        <button className="nf-status-btn" onClick={toggleLang} title={i18n.language === 'zh-CN' ? 'Switch to English' : '切换到中文'}>
          {i18n.language === 'zh-CN' ? 'EN' : '中'}
        </button>
        <button className="nf-status-btn" onClick={onSetupOpen} title={t('statusBar.setup')}>
          🧾
        </button>
        <button className="nf-status-btn" onClick={() => onSettingsOpen()} title={t('statusBar.settings')}>
          ⚙️
        </button>
        {backendOk && (
          <button
            className={`nf-status-btn nf-status-quit ${quitArmed ? 'armed' : ''}`}
            onClick={handleQuit}
            title={quitArmed ? t('statusBar.quitConfirm') : t('statusBar.quit')}
          >
            {quitArmed ? t('statusBar.quitConfirm') : '⏻'}
          </button>
        )}
        <span className="nf-status-version">beta-0.3.15</span>
      </div>

      {/* 🪝 快捷配置面板：所有改动即时生效，开启需隐私确认；「完整设置 →」定位到挂载区 */}
      <AttachQuickPanel
        open={attachQuickOpen}
        onClose={() => setAttachQuickOpen(false)}
        onOpenFullSettings={onSettingsOpen}
        onChanged={checkAttach}
      />

      {/* The server is gone by now, so this cannot be dismissed by reloading —
          it just tells the user the tab is safe to close. */}
      {quit && (
        <div className="nf-quit-overlay">
          <div className="nf-quit-card">
            <div className="nf-quit-icon">⏻</div>
            <div className="nf-quit-title">{t('statusBar.quitDone')}</div>
            <div className="nf-quit-desc">{t('statusBar.quitDoneDesc')}</div>
          </div>
        </div>
      )}
    </div>
  );
}
