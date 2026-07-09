import { useState, useEffect, useCallback, useRef, forwardRef, useImperativeHandle } from 'react';
import { useTranslation } from 'react-i18next';
import type { FileInfo, FileSaveResponse } from '@nextframe/shared';
import { getClient } from '../api/client';
import { useApp, useDispatch } from '../context/AppContext';
import './FileSidebar.css';

interface Props {
  currentFilePath: string | null;
  onFileSelect: (file: FileInfo) => void;
  onNewFile: () => void;
  onFileRenamed: (oldPath: string, file: FileInfo) => void;
}

/** Imperative handle the parent uses to force a file-list reload
 *  (replacing the old `window.__nf_reload_files` global hack). */
export interface FileSidebarHandle {
  reloadFiles: () => void;
}

export const FileSidebar = forwardRef<FileSidebarHandle, Props>(function FileSidebar(
  { currentFilePath, onFileSelect, onNewFile, onFileRenamed },
  ref,
) {
  const { settings } = useApp();
  const { t } = useTranslation();
  const dispatch = useDispatch();
  const [files, setFiles] = useState<FileInfo[]>([]);
  const [collapsed, setCollapsed] = useState(false);
  const [loading, setLoading] = useState(false);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState('');
  const renameInputRef = useRef<HTMLInputElement>(null);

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
  }, [settings.folderPath, settings.backendUrl, dispatch, t]);

  useEffect(() => { loadFiles(); }, [loadFiles]);

  // Poll for file changes every 5 seconds
  useEffect(() => {
    if (!settings.folderPath) return;
    const timer = setInterval(loadFiles, 5000);
    return () => clearInterval(timer);
  }, [settings.folderPath, loadFiles]);

  // Expose reloadFiles to the parent so App can trigger a refresh after
  // save/new-file without relying on a window-polluted global.
  useImperativeHandle(ref, () => ({ reloadFiles: () => { loadFiles(); } }), [loadFiles]);

  useEffect(() => {
    if (renaming && renameInputRef.current) {
      renameInputRef.current.focus();
      renameInputRef.current.select();
    }
  }, [renaming]);

  const startRename = (f: FileInfo) => {
    setRenaming(f.path);
    setRenameValue(f.stem);
  };

  const confirmRename = async () => {
    if (!renaming || !renameValue.trim()) { setRenaming(null); return; }
    try {
      const newName = renameValue.trim() + '.md';
      if (newName === renaming.split(/[\\/]/).pop()) { setRenaming(null); return; }
      const resp = await fetch(`${settings.backendUrl}/api/files/rename`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ file_path: renaming, new_name: newName }),
      });
      if (!resp.ok) throw new Error(await resp.text());
      const data = (await resp.json()) as FileSaveResponse;
      onFileRenamed(renaming, {
        name: data.name,
        stem: data.stem,
        path: data.path,
        index: 0,
        char_count: data.char_count,
        size_bytes: data.size_bytes,
        modified: data.modified,
      });
      await loadFiles();
    } catch {
      dispatch({ type: 'SET_TOAST', payload: t('hintCard.error') });
      setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 2000);
    }
    setRenaming(null);
  };

  const cancelRename = () => setRenaming(null);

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
        <button className="nf-sidebar-title-btn" onClick={() => dispatch({ type: 'SETTINGS_UPDATE', payload: { folderPath: '' } })} title="切换项目">
          📂 文件
        </button>
        <div className="nf-sidebar-actions">
          <button className="nf-sidebar-btn" onClick={loadFiles} title="刷新">↻</button>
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
            onClick={() => renaming !== f.path && onFileSelect(f)}
            title={f.name}
          >
            <span className="nf-sidebar-item-icon">📄</span>
            {renaming === f.path ? (
              <input
                ref={renameInputRef}
                className="nf-sidebar-rename-input"
                value={renameValue}
                onChange={(e) => setRenameValue(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') confirmRename();
                  if (e.key === 'Escape') cancelRename();
                }}
                onBlur={confirmRename}
                onClick={(e) => e.stopPropagation()}
              />
            ) : (
              <span className="nf-sidebar-item-name">{f.name}</span>
            )}
            <span className="nf-sidebar-item-count">{f.char_count.toLocaleString()}</span>
            {renaming !== f.path && (
              <button
                className="nf-sidebar-rename-btn"
                onClick={(e) => { e.stopPropagation(); startRename(f); }}
                title="重命名"
              >✎</button>
            )}
          </div>
        ))}
      </div>
    </div>
  );
});
