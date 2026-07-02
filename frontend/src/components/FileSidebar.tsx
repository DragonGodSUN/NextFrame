import { useState, useEffect, useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import type { FileInfo } from '@nextframe/shared';
import { getClient } from '../api/client';
import { useApp, useDispatch } from '../context/AppContext';
import './FileSidebar.css';

interface Props {
  currentFilePath: string | null;
  onFileSelect: (file: FileInfo) => void;
  onNewFile: () => void;
}

export function FileSidebar({ currentFilePath, onFileSelect, onNewFile }: Props) {
  const { settings } = useApp();
  const { t } = useTranslation();
  const dispatch = useDispatch();
  const [files, setFiles] = useState<FileInfo[]>([]);
  const [collapsed, setCollapsed] = useState(false);
  const [loading, setLoading] = useState(false);

  const loadFiles = useCallback(async () => {
    if (!settings.folderPath) return;
    setLoading(true);
    try {
      const client = getClient(settings.backendUrl);
      const resp = await client.listFiles(settings.folderPath);
      setFiles(resp.files);
    } catch (err: any) {
      dispatch({ type: 'SET_TOAST', payload: '❌ ' + t('hintCard.error') + ': ' + (err?.message || '') });
      setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
    } finally {
      setLoading(false);
    }
  }, [settings.folderPath, settings.backendUrl, dispatch]);

  useEffect(() => {
    loadFiles();
  }, [loadFiles]);

  // Expose reload for parent
  useEffect(() => {
    (window as any).__nf_reload_files = loadFiles;
    return () => { delete (window as any).__nf_reload_files; };
  }, [loadFiles]);

  if (!settings.folderPath) return null;
  if (collapsed) {
    return (
      <div className="nf-sidebar nf-sidebar-collapsed">
        <button className="nf-sidebar-toggle" onClick={() => setCollapsed(false)} title="展开文件列表">
          📂
        </button>
      </div>
    );
  }

  return (
    <div className="nf-sidebar">
      <div className="nf-sidebar-header">
        <span className="nf-sidebar-title">📂 文件</span>
        <div className="nf-sidebar-actions">
          <button className="nf-sidebar-btn" onClick={onNewFile} title="新建文件">＋</button>
          <button className="nf-sidebar-btn" onClick={() => setCollapsed(true)} title="收起">◀</button>
        </div>
      </div>

      <div className="nf-sidebar-list">
        {loading && files.length === 0 && (
          <div className="nf-sidebar-empty">加载中…</div>
        )}
        {!loading && files.length === 0 && (
          <div className="nf-sidebar-empty">暂无文件</div>
        )}
        {files.map((f) => (
          <div
            key={f.path}
            className={`nf-sidebar-item ${f.path === currentFilePath ? 'active' : ''}`}
            onClick={() => onFileSelect(f)}
            title={f.name}
          >
            <span className="nf-sidebar-item-icon">📄</span>
            <span className="nf-sidebar-item-name">{f.name}</span>
            <span className="nf-sidebar-item-count">{f.char_count.toLocaleString()}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
