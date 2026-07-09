import { useTranslation } from 'react-i18next';
import type { FileInfo } from '@nextframe/shared';

interface Props {
  currentFile: FileInfo | null;
  charCount: number;
}

export function FocusBar({ currentFile, charCount }: Props) {
  const { t } = useTranslation();
  return (
    <div className="nf-focus-bar">
      <span className="nf-focus-hint">NextFrame · Esc {t('toolbar.focusOff')}</span>
      <span className="nf-focus-count">
        {currentFile && `${currentFile.name} · `}{charCount.toLocaleString()} 字
      </span>
    </div>
  );
}
