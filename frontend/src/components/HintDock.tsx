/**
 * Right-hand dock for the hint / guide cards (预测栏).
 *
 * Replaces the old inline block above the textarea: the dock is a proper
 * workspace column on the right of the editor, so a streaming prediction
 * never squeezes the writing area's height. A thin draggable divider sits
 * between editor and dock (useHintDock owns the width, persisted in
 * localStorage). When the card is dismissed the dock unmounts and the
 * editor regains the full width.
 */
import { type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { useHintDock } from '../hooks/useHintDock';
import './HintDock.css';

export function HintDock({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const { width, onDividerPointerDown } = useHintDock();

  return (
    <>
      <div
        className="nf-hint-dock-divider"
        role="separator"
        aria-orientation="vertical"
        aria-label={t('hintCard.dockResize')}
        title={t('hintCard.dockResize')}
        onPointerDown={onDividerPointerDown}
      />
      <aside className="nf-hint-dock" style={{ width: `${width}px` }}>
        {children}
      </aside>
    </>
  );
}
