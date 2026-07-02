import { useState } from 'react';
import { splitReasoning } from '../api/hintStore';
import './HintCard.css';

interface Props {
  text: string;
  reasoning?: string;
  loading?: boolean;
  onDismiss: () => void;
}

export function HintCard({ text, reasoning, loading, onDismiss }: Props) {
  const [showReasoning, setShowReasoning] = useState(true);
  const paras = reasoning ? splitReasoning(reasoning) : [];

  return (
    <div className="nf-hint-card">
      <div className="nf-hint-header">
        <span className="nf-hint-label">
          {loading && !text ? '⏳ 正在生成提示…'
            : !text && paras.length > 0 ? '🧠 推理中…'
            : '💡 续写提示'}
        </span>
        <span className="nf-hint-keys">Esc 关闭 · 已存入历史</span>
      </div>
      <div className="nf-hint-body" tabIndex={-1}>
        {text || (loading ? ' ' : ' ')}
        {loading && !text && <span className="nf-cursor-blink" />}
      </div>
      {paras.length > 0 && (
        <div className="nf-hint-reasoning">
          <button
            className="nf-reasoning-toggle"
            onClick={() => setShowReasoning((v) => !v)}
          >
            {showReasoning ? '🧠 隐藏推理过程 ▲' : '🧠 查看推理过程 ▼'}
          </button>
          {showReasoning && (
            <div className="nf-reasoning-body">
              {paras.map((p, i) => (
                <p key={i} className="nf-reasoning-para">{p}</p>
              ))}
            </div>
          )}
        </div>
      )}
      <div className="nf-hint-actions">
        <button className="nf-btn nf-btn-cancel" onClick={onDismiss}>
          {loading ? '取消' : '关闭'}
        </button>
      </div>
    </div>
  );
}
