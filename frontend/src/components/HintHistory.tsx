import { useState, useEffect } from 'react';
import { getHints, formatHintTime, clearHints, type HintRecord } from '../api/hintStore';
import './HintHistory.css';

interface Props {
  open: boolean;
  onClose: () => void;
}

export function HintHistory({ open, onClose }: Props) {
  const [hints, setHints] = useState<HintRecord[]>([]);
  const [selected, setSelected] = useState<HintRecord | null>(null);

  useEffect(() => {
    if (open) {
      setHints(getHints());
      setSelected(null);
    }
  }, [open]);

  if (!open) return null;

  return (
    <div className="nf-history-overlay" onClick={onClose}>
      <div className="nf-history" onClick={(e) => e.stopPropagation()}>
        <div className="nf-history-header">
          <span>📋 提示历史</span>
          <div className="nf-history-header-actions">
            {hints.length > 0 && (
              <button
                className="nf-history-clear"
                onClick={() => { clearHints(); setHints([]); setSelected(null); }}
              >
                清空
              </button>
            )}
            <button className="nf-settings-close" onClick={onClose}>✕</button>
          </div>
        </div>

        <div className="nf-history-body">
          {selected ? (
            /* Detail view */
            <div className="nf-history-detail">
              <button className="nf-history-back" onClick={() => setSelected(null)}>
                ← 返回列表
              </button>
              <div className="nf-history-detail-meta">
                {formatHintTime(selected.timestamp)} · {selected.mode === 'hint' ? '💡 提示' : '📄 草稿'} · t={selected.temperature}
              </div>
              <div className="nf-history-detail-context">
                上下文：{selected.context || '(空)'}
              </div>
              <div className="nf-history-detail-text">
                {selected.hintText}
              </div>
            </div>
          ) : hints.length === 0 ? (
            <div className="nf-history-empty">
              暂无提示记录
              <br />
              <span className="nf-history-empty-hint">按 F2 获取提示后会自动记录</span>
            </div>
          ) : (
            /* List view */
            <div className="nf-history-list">
              {hints.map((h) => (
                <div
                  key={h.id}
                  className="nf-history-item"
                  onClick={() => setSelected(h)}
                >
                  <div className="nf-history-item-time">{formatHintTime(h.timestamp)}</div>
                  <div className="nf-history-item-preview">{h.hintText.slice(0, 80)}{h.hintText.length > 80 ? '…' : ''}</div>
                  <div className="nf-history-item-meta">
                    {h.mode === 'hint' ? '💡' : '📄'} · {h.context.slice(0, 30)}…
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
