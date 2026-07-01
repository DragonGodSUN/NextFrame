import './HintCard.css';

interface Props {
  text: string;
  loading?: boolean;
  onDismiss: () => void;
}

export function HintCard({ text, loading, onDismiss }: Props) {
  return (
    <div className="nf-hint-card">
      <div className="nf-hint-header">
        <span className="nf-hint-label">
          {loading ? '⏳ 正在生成提示…' : '💡 续写提示'}
        </span>
        <span className="nf-hint-keys">Esc 关闭 · 已存入历史</span>
      </div>
      {!loading && (
        <div className="nf-hint-body" tabIndex={-1}>
          {text || ' '}
          <span className="nf-cursor-blink" />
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
