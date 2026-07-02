import { useState, useEffect, useCallback } from 'react';
import { getClient } from '../api/client';
import { useApp, useDispatch } from '../context/AppContext';
import './StatusBar.css';

interface Props {
  onSettingsOpen: () => void;
  onMonitorOpen: () => void;
}

export function StatusBar({ onSettingsOpen, onMonitorOpen }: Props) {
  const { settings, generating, theme } = useApp();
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

  return (
    <div className="nf-statusbar">
      <div className="nf-statusbar-left">
        <span
          className={`nf-status-dot ${restarting ? 'nf-status-checking' : backendOk === null ? 'nf-status-checking' : backendOk ? 'nf-status-ok' : 'nf-status-err'}`}
        />
        <span className="nf-status-text">
          {restarting ? '重启中…' : backendOk === null ? '检查中…' : backendOk ? '后端已连接' : '后端未连接'}
        </span>
        {generating && (
          <button className="nf-status-generating" onClick={onMonitorOpen} title="查看生成进度">
            ⏳ 生成中…
          </button>
        )}
      </div>

      <div className="nf-statusbar-right">
        {/* Restart backend */}
        {backendOk && (
          <button
            className="nf-status-btn"
            onClick={handleRestart}
            title="重启后端服务"
            disabled={restarting}
          >
            🔄
          </button>
        )}
        <button
          className={`nf-status-btn ${theme === 'light' ? 'active' : ''}`}
          onClick={toggleTheme}
          title={theme === 'dark' ? '切换亮色主题' : '切换暗色主题'}
        >
          {theme === 'dark' ? '☀️' : '🌙'}
        </button>
        <button className="nf-status-btn" onClick={onSettingsOpen} title="设置">
          ⚙️
        </button>
        <span className="nf-status-version">beta 0.1.9</span>
      </div>
    </div>
  );
}
