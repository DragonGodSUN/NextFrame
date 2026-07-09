import { useState, useEffect, useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { getClient } from '../api/client';
import { useApp, useDispatch } from '../context/AppContext';
import './StatusBar.css';

interface Props {
  onSettingsOpen: () => void;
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

  useEffect(() => {
    checkHealth();
    const interval = setInterval(checkHealth, 15000);
    return () => clearInterval(interval);
  }, [checkHealth]);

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
        <button className="nf-status-btn" onClick={onSettingsOpen} title={t('statusBar.settings')}>
          ⚙️
        </button>
        <span className="nf-status-version">beta 0.1.9</span>
      </div>
    </div>
  );
}
