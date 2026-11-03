import { useTranslation } from 'react-i18next';
import type { ContextWarning, ContextWarningChoice } from '../hooks/useHintGeneration';
import './ConfirmModal.css';

interface Props {
  warning: ContextWarning | null;
  onResolve: (choice: ContextWarningChoice) => void;
}

/**
 * Over-limit warning for prediction contexts (hint mode / guide cursor
 * flavor). Fires when the preceding text exceeds the configured
 * hintContextLimit; the user decides between truncating (sentence-
 * boundary-aligned) and sending the full context.
 */
export function ContextLimitModal({ warning, onResolve }: Props) {
  const { t } = useTranslation();

  if (!warning) return null;

  return (
    <div className="nf-modal-overlay" onClick={() => onResolve('cancel')}>
      <div className="nf-modal" style={{ maxWidth: 460 }} onClick={(e) => e.stopPropagation()}>
        <div className="nf-modal-header">
          <span className="nf-modal-icon">⚠️</span>
          <span className="nf-modal-title">{t('hintCard.overLimitTitle')}</span>
        </div>
        <span className="nf-setting-desc" style={{ display: 'block', marginTop: 10 }}>
          {t('hintCard.overLimitBody', {
            actual: warning.actual.toLocaleString(),
            limit: warning.limit.toLocaleString(),
          })}
        </span>
        <span className="nf-setting-desc" style={{ display: 'block', marginTop: 6 }}>
          {t('hintCard.overLimitHint', { limit: warning.limit.toLocaleString() })}
        </span>
        <div className="nf-btn-row" style={{ marginTop: 14 }}>
          <button className="nf-btn nf-btn-cancel" onClick={() => onResolve('cancel')}>
            {t('confirmModal.cancel')}
          </button>
          <button className="nf-btn nf-btn-primary" onClick={() => onResolve('full')}>
            {t('hintCard.overLimitFull')}
          </button>
          <button className="nf-btn nf-btn-confirm" onClick={() => onResolve('truncate')}>
            ✂️ {t('hintCard.overLimitTruncate', { limit: warning.limit.toLocaleString() })}
          </button>
        </div>
      </div>
    </div>
  );
}
