import { useTranslation } from 'react-i18next';
import { useApp, useDispatch } from '../context/AppContext';
import './QuickParams.css';

interface Props {
  open: boolean;
  onClose: () => void;
  mode: 'hint' | 'memory' | 'guide' | 'draft';
}

export function QuickParams({ open, onClose, mode }: Props) {
  const { settings } = useApp();
  const { t } = useTranslation();
  const dispatch = useDispatch();

  if (!open) return null;

  const update = (patch: Partial<typeof settings>) => {
    dispatch({ type: 'SETTINGS_UPDATE', payload: patch });
  };

  return (
    <div className="nf-params-overlay" onClick={onClose}>
      <div className="nf-params" onClick={(e) => e.stopPropagation()}>
        <div className="nf-params-header">
          <span>🎚️ {t('quickParams.title')}</span>
          <button className="nf-settings-close" onClick={onClose}>✕</button>
        </div>

        <label className="nf-params-label">
          {t('quickParams.temperature')}
          <div className="nf-params-row">
            <input type="range" min={0} max={2.0} step={0.1}
              value={settings.temperature}
              onChange={(e) => update({ temperature: Number(e.target.value) })} />
            <span className="nf-params-value">{settings.temperature}</span>
          </div>
          <span className="nf-params-desc">
            {settings.temperature < 0.5 ? t('settings.tempConservative') : settings.temperature < 1.0 ? t('settings.tempSlight') : settings.temperature < 1.5 ? t('settings.tempCreative') : t('settings.tempWild')}
          </span>
        </label>

        {mode === 'hint' && (
          <label className="nf-params-label">
            {t('quickParams.hintWordCount')}
            <div className="nf-params-row">
              <input type="range" min={20} max={500} step={10}
                value={settings.hintWordCount}
                onChange={(e) => update({ hintWordCount: Number(e.target.value) } as any)} />
              <span className="nf-params-value">{settings.hintWordCount}</span>
            </div>
            <span className="nf-params-desc">{t('quickParams.hintTokenEstimate', { tokens: Math.round(settings.hintWordCount / 0.6) })}</span>
          </label>
        )}

        {mode === 'memory' && (
          <>
            <label className="nf-params-label">
              {t('quickParams.hintWordCount')}
              <div className="nf-params-row">
                <input type="range" min={20} max={500} step={10}
                  value={settings.hintWordCount}
                  onChange={(e) => update({ hintWordCount: Number(e.target.value) } as any)} />
                <span className="nf-params-value">{settings.hintWordCount}</span>
              </div>
              <span className="nf-params-desc">{t('quickParams.hintTokenEstimate', { tokens: Math.round(settings.hintWordCount / 0.6) })}</span>
            </label>
            <div className="nf-params-label">
              {t('quickParams.memoryStartChapter')}
              <div className="nf-params-row">
                <input type="range" min={1} max={50} step={1}
                  value={settings.memoryStartChapter}
                  onChange={(e) => update({ memoryStartChapter: Number(e.target.value) } as any)} />
                <span className="nf-params-value">{settings.memoryStartChapter}</span>
              </div>
              <span className="nf-params-desc">
                {settings.memoryStartChapter === 1
                  ? t('quickParams.memoryFromStart')
                  : t('quickParams.memoryFromChapter', { n: settings.memoryStartChapter })}
              </span>
            </div>
            <label className="nf-params-label">
              <span style={{ marginBottom: 4, display: 'block' }}>{t('quickParams.memoryContextLabel')}</span>
              <div className="nf-params-row" style={{ gap: 0 }}>
                <button
                  className={`nf-mode-btn ${settings.memoryContextMode === 'end' ? 'active' : ''}`}
                  onClick={(e) => { e.preventDefault(); update({ memoryContextMode: 'end' } as any); }}
                  style={{ borderRadius: '4px 0 0 4px', flex: 1, textAlign: 'center', fontSize: 12 }}
                >
                  📄 {t('quickParams.memoryContextEnd')}
                </button>
                <button
                  className={`nf-mode-btn ${settings.memoryContextMode === 'cursor' ? 'active' : ''}`}
                  onClick={(e) => { e.preventDefault(); update({ memoryContextMode: 'cursor' } as any); }}
                  style={{ borderRadius: '0 4px 4px 0', flex: 1, textAlign: 'center', fontSize: 12, borderLeft: 'none' }}
                >
                  📍 {t('quickParams.memoryContextCursor')}
                </button>
              </div>
            </label>
            <div className="nf-params-desc" style={{ marginTop: 6 }}>
              🗄️ {t('quickParams.memoryCacheNote')}
            </div>
          </>
        )}

        {mode === 'guide' && (
          <>
            <label className="nf-params-label">
              {t('quickParams.guideWordCount')}
              <div className="nf-params-row">
                <input type="range" min={20} max={500} step={10}
                  value={settings.hintWordCount}
                  onChange={(e) => update({ hintWordCount: Number(e.target.value) } as any)} />
                <span className="nf-params-value">{settings.hintWordCount}</span>
              </div>
              <span className="nf-params-desc">{t('quickParams.hintTokenEstimate', { tokens: Math.round(settings.hintWordCount / 0.6) })}</span>
            </label>
            <div className="nf-params-label">
              <span style={{ marginBottom: 4, display: 'block' }}>{t('quickParams.guideContextLabel')}</span>
              <div className="nf-params-row" style={{ gap: 0 }}>
                <button
                  className={`nf-mode-btn ${settings.guideContextMode === 'cursor' ? 'active' : ''}`}
                  onClick={(e) => { e.preventDefault(); update({ guideContextMode: 'cursor' } as any); }}
                  style={{ borderRadius: '4px 0 0 4px', flex: 1, textAlign: 'center', fontSize: 12 }}
                >
                  📍 {t('quickParams.guideContextCursor')}
                </button>
                <button
                  className={`nf-mode-btn ${settings.guideContextMode === 'memory' ? 'active' : ''}`}
                  onClick={(e) => { e.preventDefault(); update({ guideContextMode: 'memory' } as any); }}
                  style={{ borderRadius: '0 4px 4px 0', flex: 1, textAlign: 'center', fontSize: 12, borderLeft: 'none' }}
                >
                  📚 {t('quickParams.guideContextMemory')}
                </button>
              </div>
            </div>
            {settings.guideContextMode === 'memory' && (
              <>
                <label className="nf-params-label">
                  {t('quickParams.memoryStartChapter')}
                  <div className="nf-params-row">
                    <input type="range" min={1} max={50} step={1}
                      value={settings.memoryStartChapter}
                      onChange={(e) => update({ memoryStartChapter: Number(e.target.value) } as any)} />
                    <span className="nf-params-value">{settings.memoryStartChapter}</span>
                  </div>
                  <span className="nf-params-desc">
                    {settings.memoryStartChapter === 1
                      ? t('quickParams.memoryFromStart')
                      : t('quickParams.memoryFromChapter', { n: settings.memoryStartChapter })}
                  </span>
                </label>
                <div className="nf-params-desc" style={{ marginTop: 6 }}>
                  🗄️ {t('quickParams.memoryCacheNote')}
                </div>
              </>
            )}
          </>
        )}

        {mode === 'draft' && (
          <label className="nf-params-label">
            {t('quickParams.draftWordCount')}<br /><span className="nf-params-token-hint">{t('quickParams.draftTokenEstimate', { tokens: Math.round(settings.draftWordCount * 0.6) })}</span>
            <div className="nf-params-row">
              <input type="range" min={500} max={10000} step={100}
                value={settings.draftWordCount}
                onChange={(e) => update({ draftWordCount: Number(e.target.value) })} />
              <span className="nf-params-value">{settings.draftWordCount.toLocaleString()}</span>
            </div>
          </label>
        )}

        {mode === 'draft' && (
          <label className="nf-params-toggle">
            <input type="checkbox" checked={settings.showConfirm}
              onChange={(e) => update({ showConfirm: e.target.checked })} />
            <span>{t('quickParams.confirmToggle')}</span>
          </label>
        )}

        <div className="nf-params-footer">
          <span className="nf-params-mode-badge">
            {mode === 'hint' ? '💡 ' + t('quickParams.hintMode')
              : mode === 'memory' ? '📚 ' + t('quickParams.memoryMode')
              : mode === 'guide' ? '🧭 ' + t('quickParams.guideMode')
              : '📄 ' + t('quickParams.draftMode')}
          </span>
        </div>
      </div>
    </div>
  );
}
