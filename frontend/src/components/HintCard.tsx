import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { splitReasoning } from '../api/hintStore';
import './HintCard.css';

interface Props {
  text: string;
  reasoning?: string;
  loading?: boolean;
  onDismiss: () => void;
}

export function HintCard({ text, reasoning, loading, onDismiss }: Props) {
  const { t } = useTranslation();
  const [showReasoning, setShowReasoning] = useState(true);
  const paras = reasoning ? splitReasoning(reasoning) : [];

  return (
    <div className="nf-hint-card">
      <div className="nf-hint-header">
        <span className="nf-hint-label">
          {loading && !text ? '⏳ ' + t('hintCard.generating')
            : !text && paras.length > 0 ? '🧠 ' + t('hintCard.reasoning')
            : '💡 ' + t('hintCard.hint')}
        </span>
        <span className="nf-hint-keys">{t('hintCard.escHint')}</span>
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
            {showReasoning ? '🧠 ' + t('hintCard.hideReasoning') : '🧠 ' + t('hintCard.showReasoning')}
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
          {loading ? t('hintCard.cancel') : t('hintCard.close')}
        </button>
      </div>
    </div>
  );
}
