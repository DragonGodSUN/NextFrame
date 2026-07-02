import { useApp, useDispatch } from '../context/AppContext';
import { splitReasoning } from '../api/hintStore';
import './DraftMonitor.css';

interface Props {
  open: boolean;
  onClose: () => void;
}

export function DraftMonitor({ open, onClose }: Props) {
  const { draftProgress, draftReasoningProgress, generating } = useApp();
  const dispatch = useDispatch();

  if (!open) return null;

  const reasoningParas = splitReasoning(draftReasoningProgress);

  return (
    <div className="nf-monitor-overlay" onClick={onClose}>
      <div className="nf-monitor" onClick={(e) => e.stopPropagation()}>
        <div className="nf-monitor-header">
          <span>📄 草稿生成监视器</span>
          <button className="nf-monitor-close" onClick={onClose}>✕</button>
        </div>
        <div className="nf-monitor-body">
          {generating && <div className="nf-monitor-status">⏳ 正在生成…</div>}
          {!generating && draftProgress && <div className="nf-monitor-status done">✅ 生成完成</div>}

          {reasoningParas.length > 0 && (
            <div className="nf-monitor-section">
              <div className="nf-monitor-section-title">🧠 推理过程</div>
              <div className="nf-monitor-reasoning">
                {reasoningParas.map((p, i) => <p key={i}>{p}</p>)}
              </div>
            </div>
          )}

          {draftProgress && (
            <div className="nf-monitor-section">
              <div className="nf-monitor-section-title">📝 正文</div>
              <div className="nf-monitor-text">{draftProgress}</div>
            </div>
          )}

          {!generating && !draftProgress && !draftReasoningProgress && (
            <div className="nf-monitor-empty">暂无生成任务</div>
          )}

          {generating && (
            <button className="nf-monitor-stop" onClick={() => {
              dispatch({ type: 'GENERATING_END' });
            }}>
              ⏹ 停止生成
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
