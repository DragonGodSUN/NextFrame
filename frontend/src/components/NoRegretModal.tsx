import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import './ConfirmModal.css';

interface Props {
  open: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

const ADMONISH_KEYS = [
  'editor.admonish0', 'editor.admonish1', 'editor.admonish2', 'editor.admonish3',
  'editor.admonish4', 'editor.admonish5', 'editor.admonish6', 'editor.admonish7',
  'editor.admonish8', 'editor.admonish9',
];
const pickAdmonish = () => ADMONISH_KEYS[Math.floor(Math.random() * ADMONISH_KEYS.length)];

/**
 * Turning 「落子无悔」off is intentionally frictionful — the mode exists to
 * stop deletion-driven paralysis, so switching it back off must be a
 * deliberate click on this modal, never a stray keystroke. A randomly
 * rotated admonition re-rolls on every open to make the moment bite.
 */
export function NoRegretModal({ open, onConfirm, onCancel }: Props) {
  const { t } = useTranslation();
  const [admonishKey, setAdmonishKey] = useState(pickAdmonish);
  useEffect(() => {
    if (open) setAdmonishKey(pickAdmonish());
  }, [open]);

  if (!open) return null;

  return (
    <div className="nf-modal-overlay" onClick={onCancel}>
      <div className="nf-modal" style={{ maxWidth: 420 }} onClick={(e) => e.stopPropagation()}>
        <div className="nf-modal-header">
          <span className="nf-modal-icon">⚫</span>
          <span className="nf-modal-title">{t('editor.noRegretModalTitle')}</span>
        </div>
        <span className="nf-setting-desc" style={{ display: 'block', marginTop: 10 }}>
          {t('editor.noRegretModalBody')}
        </span>
        <span className="nf-setting-desc" style={{ display: 'block', marginTop: 8, fontStyle: 'italic' }}>
          {t(admonishKey)}
        </span>
        <div className="nf-btn-row" style={{ marginTop: 14 }}>
          <button className="nf-btn nf-btn-cancel" onClick={onCancel}>
            {t('confirmModal.cancel')}
          </button>
          <button className="nf-btn nf-btn-confirm" onClick={onConfirm}>
            {t('editor.noRegretModalConfirm')}
          </button>
        </div>
      </div>
    </div>
  );
}
