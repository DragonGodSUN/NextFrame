import { useState, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import type { ScanResponse, GenerateResponse } from '@nextframe/shared';
import { NextFrameApiError } from '@nextframe/shared';
import { getClient } from '../api/client';
import { useApp, useDispatch } from '../context/AppContext';
import { streamFromBackend } from '../api/stream';
import { splitReasoning } from '../api/hintStore';
import './ConfirmModal.css';

type ModalState = 'ready' | 'generating' | 'complete' | 'error' | 'exceeded';

export function ConfirmModal() {
  const { settings, scanResult, confirmOpen } = useApp();
  const { t, i18n } = useTranslation();
  const dispatch = useDispatch();
  const [modalState, setModalState] = useState<ModalState>('ready');
  const [errorMsg, setErrorMsg] = useState('');
  const [lastResponse, setLastResponse] = useState<GenerateResponse | null>(null);
  const [streamingText, setStreamingText] = useState('');
  const [streamingReasoning, setStreamingReasoning] = useState('');
  const [cancelStream, setCancelStream] = useState<(() => void) | null>(null);
  const [thinkingEnabled, setThinkingEnabled] = useState(false);
  const [reasoningEffort, setReasoningEffort] = useState('high');

  // Fetch LLM config when modal opens
  useEffect(() => {
    if (!confirmOpen) return;
    getClient(settings.backendUrl)
      .getConfig()
      .then((resp) => {
        setThinkingEnabled(resp.config.thinking_enabled ?? false);
        setReasoningEffort(resp.config.reasoning_effort || 'high');
      })
      .catch(() => {});
  }, [confirmOpen, settings.backendUrl]);

  if (!confirmOpen) return null;

  // Determine effective state
  let effectiveState = modalState;
  if (scanResult?.exceeded && modalState === 'ready') {
    effectiveState = 'exceeded';
  }

  const scan = scanResult!;

  // ── Actions ──

  const handleCancel = () => {
    dispatch({ type: 'CONFIRM_CLOSE' });
    setModalState('ready');
  };

  const handleGenerate = () => {
    setStreamingText('');
    setStreamingReasoning('');
    dispatch({ type: 'GENERATING_START' });
    // Close modal immediately — generation runs in background
    dispatch({ type: 'CONFIRM_CLOSE' });
    setModalState('ready');

    const cancel = streamFromBackend(
      `${settings.backendUrl}/api/generate/stream`,
      {
        folder_path: settings.folderPath,
        draft_word_count: settings.draftWordCount,
        temperature: settings.temperature,
        lang: i18n.language,
      },
      {
        onToken: (_delta, accumulated) => {
          setStreamingText(accumulated);
          dispatch({ type: 'DRAFT_PROGRESS', payload: { text: accumulated, reasoning: '' } });
        },
        onReasoning: (_delta, accumulated) => {
          setStreamingReasoning(accumulated);
          dispatch({ type: 'DRAFT_PROGRESS', payload: { text: '', reasoning: accumulated } });
        },
        onDone: (fullText) => {
          dispatch({ type: 'GENERATING_END' });
        },
        onError: (msg) => {
          dispatch({ type: 'GENERATING_END' });
          dispatch({ type: 'SET_TOAST', payload: '❌ ' + t('confirmModal.draftFailed') + '：' + msg.slice(0, 50) });
          setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 5000);
        },
        onSaved: (filepath) => {
          dispatch({ type: 'SET_TOAST', payload: '✅ ' + t('confirmModal.draftSaved') + '：' + filepath });
          setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 5000);
        },
      },
    );
  };

  const handleRetry = () => {
    setModalState('ready');
    setErrorMsg('');
  };

  // ── Render ──

  return (
    <div className="nf-modal-overlay" onClick={handleCancel}>
      <div className="nf-modal" onClick={(e) => e.stopPropagation()}>
        {/* Header */}
        <div className="nf-modal-header">
          <span className="nf-modal-icon">📝</span>
          <span className="nf-modal-title">{t('confirmModal.title')}</span>
        </div>

        {/* Privacy notice */}
        <div className="nf-privacy-notice">
          ⚠️ {t('confirmModal.privacy')}
        </div>

        {/* Exceeded view */}
        {effectiveState === 'exceeded' && (
          <div className="nf-exceeded">
            <div className="nf-exceeded-banner">
              ⚠️⚠️⚠️ {t('confirmModal.exceeded', { total: scan.total_tokens.toLocaleString(), limit: ((scan.limit / 1_000_000)).toFixed(0) })}
            </div>
            <p className="nf-exceeded-hint">{t('confirmModal.exceededHint')}</p>
            <div className="nf-btn-row">
              <button className="nf-btn nf-btn-primary" onClick={handleCancel}>{t('confirmModal.gotIt')}</button>
            </div>
          </div>
        )}

        {/* Generating view */}
        {effectiveState === 'generating' && (
          <div className="nf-generating">
            <div className="nf-spinner">⏳</div>
            <p className="nf-generating-text">{t('confirmModal.generating')}</p>
            <p className="nf-generating-hint">{t('confirmModal.generatingHint')}</p>
            {streamingReasoning && (
              <div className="nf-streaming-reasoning">
                <div className="nf-streaming-reasoning-label">🧠 {t('confirmModal.streamingReasoning')}</div>
                <div className="nf-streaming-reasoning-text">
                  {splitReasoning(streamingReasoning).map((p, i) => (
                    <p key={i} className="nf-reasoning-para">{p}</p>
                  ))}
                </div>
              </div>
            )}
            {streamingText && (
              <div className="nf-streaming-preview">
                {streamingText.slice(-300)}
              </div>
            )}
            <div className="nf-btn-row">
              <button className="nf-btn nf-btn-cancel" onClick={handleCancel}>{t('confirmModal.cancelGen')}</button>
            </div>
          </div>
        )}

        {/* Complete view */}
        {effectiveState === 'complete' && lastResponse && (
          <div className="nf-complete">
            <div className="nf-complete-icon">✅</div>
            <p className="nf-complete-text">{t('confirmModal.done')}</p>
            <p className="nf-complete-path">{lastResponse.file_name}</p>
          </div>
        )}

        {/* Error view */}
        {effectiveState === 'error' && (
          <div className="nf-error">
            <div className="nf-error-icon">❌</div>
            <p className="nf-error-text">{t('confirmModal.error')}</p>
            <div className="nf-error-detail">{errorMsg}</div>
            <div className="nf-btn-row">
              <button className="nf-btn nf-btn-cancel" onClick={handleCancel}>{t('confirmModal.cancel')}</button>
              <button className="nf-btn nf-btn-primary" onClick={handleRetry}>{t('confirmModal.retry')}</button>
            </div>
          </div>
        )}

        {/* Ready view */}
        {effectiveState === 'ready' && scan && (
          <>
            <div className="nf-section-title">─── {t('confirmModal.context')} ───</div>
            <div className="nf-info-row">{t('confirmModal.project')}：{scan.chapters[0]?.path.split(/[\\/]/).slice(-2, -1)[0] || settings.folderPath}</div>
            <div className="nf-info-row">
              {t('confirmModal.chapters', { count: scan.chapter_count })}
              {scan.chapters.length > 0 && <>（{scan.chapters[0].name} ~ {scan.chapters[scan.chapters.length - 1].name}）</>}
            </div>
            <div className="nf-info-row">{t('confirmModal.totalWords', { words: scan.total_words.toLocaleString(), tokens: scan.total_tokens.toLocaleString() })}</div>

            {/* Params */}
            <div className="nf-section-title">─── {t('confirmModal.params')} ───</div>
            <div className="nf-info-row">{t('confirmModal.targetWords', { count: settings.draftWordCount.toLocaleString() })}</div>
            <div className="nf-info-row">
              {t('confirmModal.temperature', { value: settings.temperature })}
              {thinkingEnabled && <span className="nf-info-ignored">{t('confirmModal.temperatureIgnored')}</span>}
            </div>
            <div className="nf-info-row">
              {thinkingEnabled
                ? t('confirmModal.thinkingEnabled', { effort: reasoningEffort })
                : t('confirmModal.thinkingDisabled')}
            </div>
            <div className="nf-info-row">
              续写锚点：文档末尾{scan.chapters.length > 0 && <>（{scan.chapters[scan.chapters.length - 1].name}结尾）</>}
            </div>

            {/* Save location */}
            <div className="nf-section-title">─── {t('confirmModal.saveLocation')} ───</div>
            <div className="nf-info-row nf-path">📂 {t('confirmModal.savePath', { path: settings.folderPath })}</div>

            {/* Warning */}
            <div className="nf-warning">
              ⚠️ {t('confirmModal.warning')}
            </div>

            {/* Buttons */}
            <div className="nf-btn-row">
              <button className="nf-btn nf-btn-cancel" onClick={handleCancel}>{t('confirmModal.cancel')}</button>
              <button className="nf-btn nf-btn-confirm" onClick={handleGenerate}>✅ {t('confirmModal.confirm')}</button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
