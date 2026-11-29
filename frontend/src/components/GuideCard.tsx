import { useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { splitReasoning, splitSuggestions } from '../api/hintStore';
import { useFloatWindow, type FloatWindowApi } from '../hooks/useFloatWindow';
import type { HintUsage } from '../api/stream';
import './HintCard.css';
import './GuideCard.css';

interface Props {
  text: string;
  reasoning?: string;
  loading?: boolean;
  onDismiss: () => void;
  usage?: HintUsage;
  /** Hoisted float state from the App — see HintCard. */
  float?: FloatWindowApi;
}

/**
 * Guidance card — the guide-mode counterpart of HintCard. Renders the
 * streamed text as a numbered suggestion list when the model followed the
 * "1. / 2. / 3." format, falling back to plain text otherwise. Shares the
 * hint card's chrome (reasoning toggle, token-usage line, non-selectable body).
 */
export function GuideCard({ text, reasoning, loading, onDismiss, usage, float: floatProp }: Props) {
  const { t } = useTranslation();
  const [showReasoning, setShowReasoning] = useState(true);
  const internalFloat = useFloatWindow();
  const float = floatProp ?? internalFloat;
  const paras = reasoning ? splitReasoning(reasoning) : [];
  const suggestions = text ? splitSuggestions(text) : [];
  const promptTotal = (usage?.cacheHitTokens ?? 0) + (usage?.cacheMissTokens ?? 0);
  const cacheRate = promptTotal > 0 ? Math.round((usage?.cacheHitTokens ?? 0) / promptTotal * 100) : 0;
  const fmt = (n?: number) => (n ?? 0).toLocaleString();
  const usageParts: string[] = [];
  if ((usage?.promptTokens ?? 0) > 0) {
    usageParts.push(t('hintCard.usageInput', { tokens: fmt(usage?.promptTokens) }));
  }
  if ((usage?.completionTokens ?? 0) > 0) {
    usageParts.push(t('hintCard.usageOutput', { tokens: fmt(usage?.completionTokens) }));
  }
  if (promptTotal > 0) {
    usageParts.push(t('hintCard.usageCache', {
      rate: cacheRate, hit: fmt(usage?.cacheHitTokens), total: fmt(promptTotal),
    }));
  }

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
      {usageParts.length > 0 && (
        <div
          className="nf-hint-usage"
          title={t('hintCard.usageTitle', {
            input: fmt(usage?.promptTokens), output: fmt(usage?.completionTokens),
          })}
        >
          📊 {usageParts.join(' · ')}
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
