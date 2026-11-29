import { useTranslation } from 'react-i18next';
import type { FileInfo } from '@nextframe/shared';
import { useApp, useDispatch } from '../context/AppContext';
import type { EditorMode } from '../hooks/useHintGeneration';

interface Props {
  mode: EditorMode;
  setMode: (mode: EditorMode) => void;
  currentFile: FileInfo | null;
  dirty: boolean;
  charCount: number;
  elapsedStr: string;
  onHistoryOpen: () => void;
  onParamsToggle: () => void;
  onEventTreeOpen: () => void;
}

export function AppToolbar({
  mode, setMode, currentFile, dirty, charCount, elapsedStr,
  onHistoryOpen, onParamsToggle, onEventTreeOpen,
}: Props) {
  const { settings } = useApp();
  const { t } = useTranslation();
  const dispatch = useDispatch();

  return (
    <div className="nf-toolbar">
      <div className="nf-toolbar-left">
        <span className="nf-toolbar-title">📝 NextFrame</span>
        {settings.folderPath && (
          <>
            <button
              className="nf-mode-btn"
              onClick={() => dispatch({ type: 'SETTINGS_UPDATE', payload: { folderPath: '' } })}
              title="切换项目"
              style={{ fontSize: 12, padding: '3px 8px' }}
            >
              🏠 {t('settings.project')}
            </button>
            <button
              className="nf-mode-btn"
              onClick={() => {
                fetch(`${settings.backendUrl}/api/system/open-folder`, {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({ path: settings.folderPath }),
                });
              }}
              title={t('historyPanel.openFile')}
              style={{ fontSize: 12, padding: '3px 6px', marginLeft: 2 }}
            >
              📂
            </button>
          </>
        )}
        <div className="nf-mode-switch">
          <button
            className={`nf-mode-btn ${mode === 'hint' ? 'active' : ''}`}
            onClick={() => setMode('hint')}
            title={t('toolbar.hint') + '：' + settings.shortcutKey + ' ' + t('toolbar.f2Hint')}
          >
            💡 {t('toolbar.hint')}
          </button>
          <button
            className={`nf-mode-btn ${mode === 'memory' ? 'active' : ''}`}
            onClick={() => setMode('memory')}
            title={t('toolbar.memory') + '：' + settings.shortcutKey + ' ' + t('toolbar.f2Memory')}
          >
            📚 {t('toolbar.memory')}
          </button>
          <button
            className={`nf-mode-btn ${mode === 'guide' ? 'active' : ''}`}
            onClick={() => setMode('guide')}
            title={t('toolbar.guide') + '：' + settings.shortcutKey + ' ' + t('toolbar.f2Guide')}
          >
            🧭 {t('toolbar.guide')}
          </button>
          <button
            className={`nf-mode-btn ${mode === 'draft' ? 'active' : ''}`}
            onClick={() => setMode('draft')}
            title={t('toolbar.draft') + '：' + settings.shortcutKey + ' ' + t('toolbar.f2Draft')}
          >
            📄 {t('toolbar.draft')}
          </button>
        </div>
        <button className="nf-mode-btn nf-params-btn" onClick={onHistoryOpen} title={t('toolbar.history')}>📋</button>
        {settings.folderPath && (
          <button className="nf-mode-btn nf-params-btn" onClick={onEventTreeOpen} title={t('toolbar.eventTree')}>🌳</button>
        )}
        <button className="nf-mode-btn nf-params-btn" onClick={onParamsToggle} title={t('toolbar.params')}>🎚️</button>
        <span className="nf-toolbar-hint">
          {t('toolbar.f2Prefix')} <kbd>{settings.shortcutKey}</kbd> {mode === 'hint' ? t('toolbar.f2Hint') : mode === 'memory' ? t('toolbar.f2Memory') : mode === 'guide' ? t('toolbar.f2Guide') : t('toolbar.f2Draft')} · <kbd>Ctrl+S</kbd>
        </span>
      </div>
      <div className="nf-toolbar-right">
        {currentFile && (
          <span className="nf-toolbar-file" title={currentFile.path}>
            📄 {currentFile.name}{dirty ? ' ●' : ''}
          </span>
        )}
        <span className="nf-toolbar-stat">⏱ {elapsedStr}</span>
        <span className="nf-toolbar-stat">{charCount.toLocaleString()} 字</span>
      </div>
    </div>
  );
}
