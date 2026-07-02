import { useState, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { useApp, useDispatch } from '../context/AppContext';
import { getRecentProjects, removeProject, loadProjectConfig } from '../api/projectStore';
import './ProjectScreen.css';

interface Props {
  onProjectOpen: () => void;
}

export function ProjectScreen({ onProjectOpen }: Props) {
  const { settings } = useApp();
  const { t } = useTranslation();
  const dispatch = useDispatch();
  const [recent] = useState(() => getRecentProjects());
  const [newName, setNewName] = useState('');
  const [basePath, setBasePath] = useState('');
  const [creating, setCreating] = useState(false);

  // Load default parent path from backend
  useEffect(() => {
    fetch(`${settings.backendUrl}/api/projects/default-path`)
      .then(r => r.json())
      .then(d => { if (d.path) setBasePath(d.path); })
      .catch(() => {});
  }, [settings.backendUrl]);

  const handleOpenFolder = async () => {
    // Use a simple prompt for folder path
    const path = prompt('请输入项目文件夹路径：', settings.folderPath || '');
    if (!path) return;
    const cfg = loadProjectConfig(path);
    dispatch({
      type: 'SETTINGS_UPDATE',
      payload: {
        folderPath: path,
        draftWordCount: cfg.draftWordCount,
        temperature: cfg.temperature,
        showConfirm: cfg.showConfirm,
      },
    });
    onProjectOpen();
  };

  const handleCreateProject = async () => {
    if (!newName.trim()) return;
    setCreating(true);

    // If it looks like a full path (drive letter or / or \\), use directly
    const looksFullPath = /^[A-Za-z]:[\\/]|^[\\/]/.test(newName.trim());
    const body = looksFullPath
      ? { parent_folder: newName.trim(), project_name: '_direct_', direct_path: true }
      : { parent_folder: basePath, project_name: newName.trim() };

    try {
      const resp = await fetch(`${settings.backendUrl}/api/projects/create`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ parent_folder: basePath, project_name: newName.trim() }),
      });
      const data = await resp.json();
      if (data.status === 'ok') {
        dispatch({ type: 'SETTINGS_UPDATE', payload: { folderPath: data.project_path } });
        dispatch({ type: 'SET_TOAST', payload: `✅ 项目已创建：${data.project_name}` });
        setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 2000);
        onProjectOpen();
      } else {
        dispatch({ type: 'SET_TOAST', payload: '❌ ' + t('hintCard.error') });
        setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
      }
    } catch (err: any) {
      dispatch({ type: 'SET_TOAST', payload: '❌ ' + (err?.message || t('hintCard.error')) });
      setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
    } finally {
      setCreating(false);
    }
  };

  const handleRecentClick = (folderPath: string) => {
    const cfg = loadProjectConfig(folderPath);
    dispatch({
      type: 'SETTINGS_UPDATE',
      payload: {
        folderPath,
        draftWordCount: cfg.draftWordCount,
        temperature: cfg.temperature,
        showConfirm: cfg.showConfirm,
      },
    });
    onProjectOpen();
  };

  const handleRemoveRecent = (folderPath: string, e: React.MouseEvent) => {
    e.stopPropagation();
    removeProject(folderPath);
    // Force re-render
    dispatch({ type: 'SET_TOAST', payload: '' });
    setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 10);
  };

  return (
    <div className="nf-project-screen">
      <div className="nf-project-card">
        <h1 className="nf-project-title">📝 {t('app.title')}</h1>
        <p className="nf-project-sub">{t('projectScreen.subtitle')}</p>

        {/* Quick actions */}
        <div className="nf-project-actions">
          <button className="nf-btn nf-btn-confirm" onClick={handleOpenFolder}>
            📂 {t('projectScreen.openProject')}
          </button>
        </div>

        {/* Create new */}
        <div className="nf-project-create">
          <div className="nf-project-section-title">{t('projectScreen.newProject')}</div>
          <input
            className="nf-setting-input"
            placeholder={t('projectScreen.projectName')}
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter') handleCreateProject(); }}
          />
          {basePath && !/^[A-Za-z]:[\\/]|^[\\/]/.test(newName.trim()) && (
            <span className="nf-setting-desc">将创建于 {basePath}\{newName || '…'}</span>
          )}
          {/^[A-Za-z]:[\\/]|^[\\/]/.test(newName.trim()) && (
            <span className="nf-setting-desc">将直接使用此路径创建项目</span>
          )}
          <button
            className="nf-btn nf-btn-primary"
            onClick={handleCreateProject}
            disabled={creating || !newName.trim()}
          >
            {creating ? t('settings.testing') : t('projectScreen.create')}
          </button>
        </div>

        {/* Recent */}
        {recent.length > 0 && (
          <div className="nf-project-recent">
            <div className="nf-project-section-title">{t('projectScreen.recentProjects')}</div>
            {recent.slice(0, 6).map((p) => (
              <div
                key={p.folderPath}
                className="nf-project-recent-item"
                onClick={() => handleRecentClick(p.folderPath)}
              >
                <span className="nf-project-recent-name">
                  {p.folderPath.split(/[\\/]/).pop()}
                </span>
                <span className="nf-project-recent-path">{p.folderPath}</span>
                <button
                  className="nf-project-recent-remove"
                  onClick={(e) => handleRemoveRecent(p.folderPath, e)}
                >✕</button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
