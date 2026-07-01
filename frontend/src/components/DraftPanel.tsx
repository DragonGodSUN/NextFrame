import { useState, useEffect } from 'react';
import { useApp } from '../context/AppContext';
import './DraftPanel.css';

interface Props {
  open: boolean;
  onClose: () => void;
}

interface DraftItem {
  name: string;
  path: string;
  preview: string;
  char_count: number;
  modified: string;
}

export function DraftPanel({ open, onClose }: Props) {
  const { settings } = useApp();
  const [drafts, setDrafts] = useState<DraftItem[]>([]);
  const [selected, setSelected] = useState<DraftItem | null>(null);
  const [fullContent, setFullContent] = useState('');
  const [loading, setLoading] = useState(false);

  const loadDrafts = async () => {
    if (!settings.folderPath) return;
    setLoading(true);
    try {
      const resp = await fetch(
        `${settings.backendUrl}/api/drafts?folder_path=${encodeURIComponent(settings.folderPath)}`
      );
      const data = await resp.json();
      setDrafts(data.drafts || []);
    } catch {
      setDrafts([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (open) {
      loadDrafts();
      setSelected(null);
      setFullContent('');
    }
  }, [open, settings.folderPath]);

  const handleSelect = async (draft: DraftItem) => {
    setSelected(draft);
    setFullContent('');
    try {
      const resp = await fetch(
        `${settings.backendUrl}/api/drafts/read?file_path=${encodeURIComponent(draft.path)}`
      );
      const data = await resp.json();
      setFullContent(data.content || '');
    } catch {
      setFullContent('[读取失败]');
    }
  };

  if (!open) return null;

  const formatTime = (iso: string) => {
    const d = new Date(iso);
    const pad = (n: number) => String(n).padStart(2, '0');
    return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  };

  return (
    <div className="nf-draft-overlay" onClick={onClose}>
      <div className="nf-draft" onClick={(e) => e.stopPropagation()}>
        <div className="nf-draft-header">
          <span>📂 草稿箱</span>
          <button className="nf-settings-close" onClick={onClose}>✕</button>
        </div>

        <div className="nf-draft-body">
          {selected ? (
            <div className="nf-draft-detail">
              <button className="nf-draft-back" onClick={() => { setSelected(null); setFullContent(''); }}>
                ← 返回列表
              </button>
              <div className="nf-draft-detail-name">{selected.name}</div>
              <div className="nf-draft-detail-meta">
                {formatTime(selected.modified)} · {selected.char_count.toLocaleString()} 字
              </div>
              <div className="nf-draft-detail-text">
                {fullContent || '加载中…'}
              </div>
            </div>
          ) : (
            <>
              {loading && drafts.length === 0 && (
                <div className="nf-draft-empty">加载中…</div>
              )}
              {!loading && drafts.length === 0 && (
                <div className="nf-draft-empty">暂无草稿</div>
              )}
              {drafts.map((d) => (
                <div
                  key={d.path}
                  className="nf-draft-item"
                  onClick={() => handleSelect(d)}
                >
                  <div className="nf-draft-item-name">{d.name}</div>
                  <div className="nf-draft-item-meta">
                    {formatTime(d.modified)} · {d.char_count.toLocaleString()} 字
                  </div>
                  <div className="nf-draft-item-preview">{d.preview}</div>
                </div>
              ))}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
