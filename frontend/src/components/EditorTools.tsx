import type { FileInfo } from '@nextframe/shared';
import { useTranslation } from 'react-i18next';
import { useDispatch } from '../context/AppContext';

interface Props {
  focusMode: boolean;
  fontSize: number;
  currentFile: FileInfo | null;
  onDecreaseFont: () => void;
  onIncreaseFont: () => void;
  onSave: () => void;
}

export function EditorTools({
  focusMode, fontSize, currentFile,
  onDecreaseFont, onIncreaseFont, onSave,
}: Props) {
  const { t } = useTranslation();
  const dispatch = useDispatch();

  return (
    <div className={`nf-editor-tools ${focusMode ? 'nf-editor-tools-focus' : ''}`}>
      <button className="nf-editor-tool-btn" onClick={onDecreaseFont} title="缩小字号">A⁻</button>
      <span className="nf-editor-tool-label">{fontSize}px</span>
      <button className="nf-editor-tool-btn" onClick={onIncreaseFont} title="放大字号">A⁺</button>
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
