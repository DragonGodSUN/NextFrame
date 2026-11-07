import type { FileInfo } from '@nextframe/shared';
import { useTranslation } from 'react-i18next';
import { useDispatch } from '../context/AppContext';

interface Props {
  focusMode: boolean;
  noRegretMode: boolean;
  fontSize: number;
  currentFile: FileInfo | null;
  onDecreaseFont: () => void;
  onIncreaseFont: () => void;
  onSave: () => void;
  onNoRegretToggle: () => void;
}

export function EditorTools({
  focusMode, noRegretMode, fontSize, currentFile,
  onDecreaseFont, onIncreaseFont, onSave, onNoRegretToggle,
}: Props) {
  const { t } = useTranslation();
  const dispatch = useDispatch();

  return (
    <div className={`nf-editor-tools ${focusMode ? 'nf-editor-tools-focus' : ''}`}>
      <button className="nf-editor-tool-btn" onClick={onDecreaseFont} title="缩小字号">A⁻</button>
      <span className="nf-editor-tool-label">{fontSize}px</span>
      <button className="nf-editor-tool-btn" onClick={onIncreaseFont} title="放大字号">A⁺</button>
      <span className="nf-editor-tool-sep" />
      <button
        className={`nf-editor-tool-btn ${noRegretMode ? 'nf-editor-tool-btn-on' : ''}`}
        onClick={onNoRegretToggle}
        title={noRegretMode ? t('toolbar.noRegretActiveTitle') : t('toolbar.noRegretIdleTitle')}
      >
        {noRegretMode ? '⚫' : '⚪'} {t('toolbar.noRegret')}
      </button>
      <span className="nf-editor-tool-sep" />
      {currentFile && (
        <button className="nf-editor-tool-btn" onClick={onSave} title={t('toolbar.save') + ' (Ctrl+S)'}>💾</button>
      )}
      <button
        className="nf-editor-tool-btn"
        onClick={() => dispatch({ type: 'FOCUS_TOGGLE' })}
        title={focusMode ? t('toolbar.focusOff') : t('toolbar.focusOn')}
      >
        {focusMode ? t('toolbar.focusOff') : t('toolbar.focusOn')}
      </button>
    </div>
  );
}
