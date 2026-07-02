import { useTranslation } from 'react-i18next';
import { useApp, useDispatch } from '../context/AppContext';
import { splitReasoning } from '../api/hintStore';
import './DraftMonitor.css';

interface Props {
  open: boolean;
  onClose: () => void;
}

export function DraftMonitor({ open, onClose }: Props) {
  const { draftProgress, draftReasoningProgress, generating } = useApp();
  const { t } = useTranslation();
  const dispatch = useDispatch();

  if (!open) return null;

  const reasoningParas = splitReasoning(draftReasoningProgress);

  return (
    <div className="nf-monitor-overlay" onClick={onClose}>
      <div className="nf-monitor" onClick={(e) => e.stopPropagation()}>
        <div className="nf-monitor-header">
          <span>📄 {t('draftMonitor.title')}</span>
          <button className="nf-monitor-close" onClick={onClose}>✕</button>
        </div>
        <div className="nf-monitor-body">
          {generating && <div className="nf-monitor-status">⏳ {t('draftMonitor.generating')}</div>}
          {!generating && draftProgress && <div className="nf-monitor-status done">✅ {t('draftMonitor.done')}</div>}

          {reasoningParas.length > 0 && (
            <div className="nf-monitor-section">
              <div className="nf-monitor-section-title">🧠 {t('draftMonitor.reasoning')}</div>
              <div className="nf-monitor-reasoning">
                {reasoningParas.map((p, i) => <p key={i}>{p}</p>)}
              </div>
            </div>
          )}

          {draftProgress && (
            <div className="nf-monitor-section">
              <div className="nf-monitor-section-title">📝 {t('draftMonitor.content')}</div>
              <div className="nf-monitor-text">{draftProgress}</div>
            </div>
          )}

          {!generating && !draftProgress && !draftReasoningProgress && (
            <div className="nf-monitor-empty">{t('draftMonitor.empty')}</div>
          )}

          {generating && (
            <button className="nf-monitor-stop" onClick={() => dispatch({ type: 'GENERATING_END' })}>
              ⏹ {t('draftMonitor.stop')}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
