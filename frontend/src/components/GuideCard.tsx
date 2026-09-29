import { useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { splitReasoning, splitSuggestions } from '../api/hintStore';
import { useFloatWindow } from '../hooks/useFloatWindow';
import './HintCard.css';
import './GuideCard.css';

interface Props {
  text: string;
  reasoning?: string;
  loading?: boolean;
  onDismiss: () => void;
  cacheHitTokens?: number;
  cacheMissTokens?: number;
}

/**
 * Guidance card — the guide-mode counterpart of HintCard. Renders the
 * streamed text as a numbered suggestion list when the model followed the
 * "1. / 2. / 3." format, falling back to plain text otherwise. Shares the
 * hint card's chrome (reasoning toggle, cache line, non-selectable body).
 */
export function GuideCard({ text, reasoning, loading, onDismiss, cacheHitTokens, cacheMissTokens }: Props) {
  const { t } = useTranslation();
  const [showReasoning, setShowReasoning] = useState(true);
  const float = useFloatWindow();
  const paras = reasoning ? splitReasoning(reasoning) : [];
  const suggestions = text ? splitSuggestions(text) : [];
  const totalPrompt = (cacheHitTokens ?? 0) + (cacheMissTokens ?? 0);
  const cacheRate = totalPrompt > 0 ? Math.round((cacheHitTokens ?? 0) / totalPrompt * 100) : 0;

  const card = (
    <div
      ref={float.ref}
      className={`nf-hint-card nf-guide-card${float.floating ? ' nf-hint-card--float' : ''}`}
      style={float.windowStyle}
    >
      <div className="nf-hint-header" onPointerDown={float.onHeaderPointerDown}>
        <span className="nf-hint-label">
          {loading && !text ? '⏳ ' + t('guideCard.generating')
            : !text && paras.length > 0 ? '🧠 ' + t('hintCard.reasoning')
            : '🧭 ' + t('guideCard.title')}
        </span>
        <span className="nf-hint-header-right">
          <button
            className="nf-hint-float-btn"
            title={float.floating ? t('hintCard.dock') : t('hintCard.float')}
            onPointerDown={(e) => e.stopPropagation()}
            onClick={float.toggleFloat}
          >
            {float.floating ? '⇲' : '⧉'}
          </button>
          <span className="nf-hint-keys">{t('hintCard.escHint')}</span>
        </span>
      </div>
      {totalPrompt > 0 && (
        <div className="nf-hint-cache" title={`DeepSeek disk cache: ${cacheHitTokens} hit + ${cacheMissTokens} miss tokens`}>
          🗄️ {t('hintCard.cache')}: {cacheRate}% ({cacheHitTokens}/{totalPrompt} tokens)
        </div>
      )}
      <div className="nf-hint-body nf-guide-body" tabIndex={-1}>
        {suggestions.length > 0 ? (
          <ol className="nf-guide-list">
            {suggestions.map((s, i) => (
              <li key={i} className="nf-guide-item">
                {s}
                {loading && i === suggestions.length - 1 && <span className="nf-cursor-blink" />}
              </li>
            ))}
          </ol>
        ) : (
          <>
            {text || (loading ? ' ' : ' ')}
            {loading && !text && <span className="nf-cursor-blink" />}
          </>
        )}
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
      {float.floating && (
        <div
          className="nf-hint-resize"
          title={t('hintCard.resize')}
          onPointerDown={float.onResizePointerDown}
        />
      )}
    </div>
  );

  return float.floating ? createPortal(card, document.body) : card;
}
