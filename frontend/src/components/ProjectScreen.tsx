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
  const [recent, setRecent] = useState(() => getRecentProjects());
  const [defaultProjects, setDefaultProjects] = useState<Array<{name: string; path: string; has_content: boolean}>>([]);
  const [newName, setNewName] = useState('');
  const [basePath, setBasePath] = useState('');
  const [manualPath, setManualPath] = useState('');
  const [creating, setCreating] = useState(false);
  const [picking, setPicking] = useState(false);
  const [recentOpen, setRecentOpen] = useState(true);
  const [defaultOpen, setDefaultOpen] = useState(true);

  useEffect(() => {
    fetch(`${settings.backendUrl}/api/projects/default-path`)
      .then(r => r.json())
      .then(d => { if (d.path) setBasePath(d.path); })
      .catch(() => {});
    fetch(`${settings.backendUrl}/api/projects/list`)
      .then(r => r.json())
      .then(d => { if (d.projects) setDefaultProjects(d.projects); })
      .catch(() => {});
  }, [settings.backendUrl]);

  const toast = (msg: string, ms = 3000) => {
    dispatch({ type: 'SET_TOAST', payload: msg });
    setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), ms);
  };

  const openProject = (folderPath: string) => {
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

  /**
   * Ask the backend to open the OS folder dialog. A browser can't do this: a
   * `webkitdirectory` file input is an *upload* control (its button reads
   * 「上传」) and never reveals the absolute path the backend needs.
   */
  const handlePickFolder = async () => {
    setPicking(true);
    try {
      const resp = await fetch(`${settings.backendUrl}/api/system/pick-folder`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: t('projectScreen.pickTitle'),
          initial_dir: basePath || null,
        }),
      });
      const data = await resp.json();
      if (data.status === 'ok' && data.path) {
        openProject(data.path);
      } else if (data.status === 'unsupported') {
        toast(t('projectScreen.pickUnsupported'));
      } else if (data.status === 'busy') {
        toast(t('projectScreen.pickBusy'));
      }
      // 'cancelled' → the user closed the dialog; stay quiet.
    } catch {
      toast(t('projectScreen.pickUnsupported'));
    } finally {
      setPicking(false);
    }
  };

  const handleManualOpen = () => {
    const p = manualPath.trim();
    if (p) openProject(p);
  };

  const handleCreateProject = async () => {
    if (!newName.trim()) return;
    setCreating(true);
    try {
      const resp = await fetch(`${settings.backendUrl}/api/projects/create`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ parent_folder: basePath, project_name: newName.trim() }),
      });
      const data = await resp.json();
      if (data.status === 'ok') {
        dispatch({ type: 'SETTINGS_UPDATE', payload: { folderPath: data.project_path } });
        toast(`✅ 项目已创建：${data.project_name}`, 2000);
        onProjectOpen();
      }
    } catch (err: any) {
      toast('❌ ' + (err?.message || t('hintCard.error')));
    } finally {
      setCreating(false);
    }
  };

  const handleRemoveRecent = (folderPath: string, e: React.MouseEvent) => {
    e.stopPropagation();
    removeProject(folderPath);
    setRecent(getRecentProjects());
  };

  return (
    <div className="nf-project-screen">
      <div className="nf-project-card">
        <h1 className="nf-project-title">📝 NextFrame</h1>
        <p className="nf-project-sub">{t('projectScreen.subtitle')}</p>

        <div className="nf-project-actions">
          <button className="nf-btn nf-btn-confirm" onClick={handlePickFolder} disabled={picking}>
            📂 {picking ? t('projectScreen.picking') : t('projectScreen.openProject')}
          </button>
        </div>

        {/* Manual path entry — the fallback when no native picker is available,
            and quicker than browsing for anyone who knows the path already. */}
        <div className="nf-project-manual">
          <span className="nf-setting-desc">{t('projectScreen.orEnterPath')}</span>
          <div className="nf-project-manual-row">
            <input
              className="nf-setting-input"
              placeholder={t('projectScreen.pathPlaceholder')}
              value={manualPath}
              onChange={(e) => setManualPath(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') handleManualOpen(); }}
            />
            <button
              className="nf-btn nf-btn-primary"
              onClick={handleManualOpen}
              disabled={!manualPath.trim()}
            >
              {t('projectScreen.open')}
            </button>
          </div>
        </div>

        {/* Create new */}
        <div className="nf-project-create">
          <div className="nf-project-section-title">{t('projectScreen.newProject')}</div>
          <input className="nf-setting-input" placeholder={t('projectScreen.projectName')}
            value={newName} onChange={(e) => setNewName(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter') handleCreateProject(); }} />
          {basePath && <span className="nf-setting-desc">将创建于 {basePath}\{newName || '…'}</span>}
          <button className="nf-btn nf-btn-primary" onClick={handleCreateProject}
            disabled={creating || !newName.trim()}>
            {creating ? t('settings.testing') : t('projectScreen.create')}
          </button>
        </div>


        {/* Recent projects (collapsible, shown first) */}
        {recent.length > 0 && (
          <div className="nf-project-recent">
            <button className="nf-project-collapse-btn" onClick={() => setRecentOpen(!recentOpen)}>
              {recentOpen ? '▼' : '▶'} {t('projectScreen.recentProjects')} ({recent.length})
            </button>
            {recentOpen && recent.slice(0, 8).map((p) => (
              <div key={p.folderPath} className="nf-project-recent-item" onClick={() => openProject(p.folderPath)}>
                <span className="nf-project-recent-name">{p.folderPath.split(/[\\/]/).pop()}</span>
                <span className="nf-project-recent-path">{p.folderPath}</span>
                <button className="nf-project-recent-remove" onClick={(e) => handleRemoveRecent(p.folderPath, e)}>✕</button>
              </div>
            ))}
          </div>
        )}

        {/* Default directory projects (collapsible) */}
        {defaultProjects.length > 0 && (
          <div className="nf-project-recent">
            <button className="nf-project-collapse-btn" onClick={() => setDefaultOpen(!defaultOpen)}>
              {defaultOpen ? '▼' : '▶'} {t('projectScreen.defaultProjects')} ({defaultProjects.length})
            </button>
            {defaultOpen && defaultProjects.map((p) => (
              <div key={p.path} className="nf-project-recent-item" onClick={() => openProject(p.path)}>
                <span className="nf-project-recent-name">{p.name}</span>
                <span className="nf-project-recent-path">{p.path}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
