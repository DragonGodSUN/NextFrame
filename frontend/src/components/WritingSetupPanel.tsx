import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { getClient } from '../api/client';
import { saveProjectConfig } from '../api/projectStore';
import {
  emptyWritingSetup,
  emptyWritingSetupCharacter,
  hasWritingSetupContent,
  parseWritingSetup,
  serializeWritingSetup,
  type WritingSetupCharacter,
  type WritingSetupForm,
} from '../api/writingSetup';
import { useApp, useDispatch } from '../context/AppContext';
import './WritingSetupPanel.css';

interface Props {
  open: boolean;
  onClose: () => void;
}

export function WritingSetupPanel({ open, onClose }: Props) {
  const { settings } = useApp();
  const { t, i18n } = useTranslation();
  const dispatch = useDispatch();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [setupForm, setSetupForm] = useState<WritingSetupForm>(emptyWritingSetup());
  const [setupExists, setSetupExists] = useState(false);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [pendingDeleteIndex, setPendingDeleteIndex] = useState<number | null>(null);

  useEffect(() => {
    if (!open || !settings.folderPath) {
      setSetupForm(emptyWritingSetup());
      setSetupExists(false);
      return;
    }
    setLoading(true);
    getClient(settings.backendUrl)
      .getProjectSettings(settings.folderPath, i18n.language)
      .then((resp) => {
        setSetupForm(parseWritingSetup(resp.raw || '', resp.meta || {}, resp.body));
        setSetupExists(resp.exists);
      })
      .catch(() => {
        dispatch({ type: 'SET_TOAST', payload: { key: 'toast.backendFailed' } });
      })
      .finally(() => setLoading(false));
  }, [open, settings.folderPath, settings.backendUrl, i18n.language, dispatch]);

  if (!open) return null;

  const updateSetup = (patch: Partial<WritingSetupForm>) => {
    setSetupForm((prev) => ({ ...prev, ...patch }));
  };

  const updateCharacter = (index: number, patch: Partial<WritingSetupCharacter>) => {
    setSetupForm((prev) => ({
      ...prev,
      characters: prev.characters.map((character, i) => (
        i === index ? { ...character, ...patch } : character
      )),
    }));
  };

  const addCharacter = () => {
    setSetupForm((prev) => ({
      ...prev,
      characters: [...prev.characters, emptyWritingSetupCharacter()],
    }));
  };

  const confirmRemoveCharacter = () => {
    if (pendingDeleteIndex === null) return;
    setSetupForm((prev) => ({
      ...prev,
      characters: prev.characters.filter((_, i) => i !== pendingDeleteIndex),
    }));
    setPendingDeleteIndex(null);
  };

  const saveSetup = async () => {
    if (!settings.folderPath) return;
    setSaving(true);
    try {
      const raw = serializeWritingSetup(setupForm);
      await getClient(settings.backendUrl).updateProjectSettings(settings.folderPath, raw, i18n.language);
      setSetupExists(hasWritingSetupContent(setupForm));
      dispatch({ type: 'SET_TOAST', payload: { key: 'settings.setupSaved' } });
      setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 1800);
    } catch {
      dispatch({ type: 'SET_TOAST', payload: { key: 'hintCard.error' } });
    } finally {
      setSaving(false);
    }
  };

  const importSetupFile = async (file: File) => {
    const raw = await file.text();
    setSetupForm(parseWritingSetup(raw));
    dispatch({ type: 'SET_TOAST', payload: { key: 'settings.setupImported' } });
    setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 1800);
  };

  const exportSetupFile = () => {
    const raw = serializeWritingSetup(setupForm);
    const blob = new Blob([raw], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    const safeTitle = setupForm.title.trim().replace(/[\\/:*?"<>|]+/g, '_') || '设定';
    link.href = url;
    link.download = `${safeTitle}.nextframe-setup.md`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  const updatePrefixSwitch = (
    key: 'setupPrefixHint' | 'setupPrefixMemory' | 'setupPrefixDraft',
    value: boolean,
  ) => {
    dispatch({ type: 'SETTINGS_UPDATE', payload: { [key]: value } });
    if (settings.folderPath) {
      saveProjectConfig(settings.folderPath, { [key]: value });
    }
  };

  return (
    <div className="nf-setup-overlay" onClick={onClose}>
      <div className="nf-setup-panel" onClick={(e) => e.stopPropagation()}>
        <div className="nf-setup-header">
          <div>
            <span>{t('settings.setupTitle')}</span>
            {setupExists && <span className="nf-setup-badge">{t('settings.setupActive')}</span>}
          </div>
          <button className="nf-setup-close" onClick={onClose}>x</button>
        </div>

        <div className="nf-setup-body">
          {!settings.folderPath ? (
            <div className="nf-setup-empty">{t('toast.noFolder')}</div>
          ) : (
            <>
              <div className="nf-setup-actions">
                <span className="nf-setting-desc">{t('settings.setupDesc')}</span>
                <div className="nf-setup-action-buttons">
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".md,.markdown,.txt"
                    hidden
                    onChange={(e) => {
                      const file = e.target.files?.[0];
                      if (file) void importSetupFile(file);
                      e.currentTarget.value = '';
                    }}
                  />
                  <button className="nf-btn nf-btn-cancel" onClick={() => fileInputRef.current?.click()}>
                    {t('settings.setupImport')}
                  </button>
                  <button className="nf-btn nf-btn-cancel" onClick={exportSetupFile}>
                    {t('settings.setupExport')}
                  </button>
                </div>
              </div>

              <div className="nf-setup-prefix-controls">
                <div className="nf-setup-prefix-title">{t('settings.setupPrefixControl')}</div>
                <label className="nf-setting-toggle">
                  <input
                    type="checkbox"
                    checked={settings.setupPrefixHint}
                    onChange={(e) => updatePrefixSwitch('setupPrefixHint', e.target.checked)}
                  />
                  <span>{t('settings.setupPrefixHint')}</span>
                </label>
                <label className="nf-setting-toggle">
                  <input
                    type="checkbox"
                    checked={settings.setupPrefixMemory}
                    onChange={(e) => updatePrefixSwitch('setupPrefixMemory', e.target.checked)}
                  />
                  <span>{t('settings.setupPrefixMemory')}</span>
                </label>
                <label className="nf-setting-toggle">
                  <input
                    type="checkbox"
                    checked={settings.setupPrefixDraft}
                    onChange={(e) => updatePrefixSwitch('setupPrefixDraft', e.target.checked)}
                  />
                  <span>{t('settings.setupPrefixDraft')}</span>
                </label>
              </div>

              <div className="nf-setup-grid" aria-busy={loading || saving}>
                <label className="nf-setting-label nf-setup-field">
                  {t('settings.setupWorkTitle')}
                  <input
                    className="nf-setting-input"
                    value={setupForm.title}
                    onChange={(e) => updateSetup({ title: e.target.value })}
                    placeholder={t('settings.setupWorkTitlePlaceholder') as string}
                    disabled={loading || saving}
                  />
                </label>
                <label className="nf-setting-label nf-setup-field">
                  {t('settings.setupGenre')}
                  <input
                    className="nf-setting-input"
                    value={setupForm.genre}
                    onChange={(e) => updateSetup({ genre: e.target.value })}
                    placeholder={t('settings.setupGenrePlaceholder') as string}
                    list="nf-setup-genre-options"
                    disabled={loading || saving}
                  />
                  <datalist id="nf-setup-genre-options">
                    <option value="玄幻" />
                    <option value="奇幻" />
                    <option value="科幻" />
                    <option value="都市" />
                    <option value="悬疑" />
                    <option value="言情" />
                    <option value="历史" />
                    <option value="武侠" />
                    <option value="轻小说" />
                    <option value="其他" />
                  </datalist>
                </label>
                <label className="nf-setting-label nf-setup-field">
                  {t('settings.setupStyle')}
                  <textarea
                    className="nf-setup-textarea compact"
                    value={setupForm.style}
                    onChange={(e) => updateSetup({ style: e.target.value })}
                    placeholder={t('settings.setupStylePlaceholder') as string}
                    spellCheck={false}
                    disabled={loading || saving}
                    rows={3}
                  />
                </label>
                <label className="nf-setting-label nf-setup-field">
                  {t('settings.setupWorldbuilding')}
                  <textarea
                    className="nf-setup-textarea"
                    value={setupForm.worldbuilding}
                    onChange={(e) => updateSetup({ worldbuilding: e.target.value })}
                    placeholder={t('settings.setupWorldbuildingPlaceholder') as string}
                    spellCheck={false}
                    disabled={loading || saving}
                    rows={4}
                  />
                </label>
                <div className="nf-setup-field nf-setup-character-list">
                  <div className="nf-character-list-header">
                    <span>{t('settings.setupCharacters')}</span>
                    <button type="button" className="nf-setup-add-btn" onClick={addCharacter} disabled={loading || saving}>
                      {t('settings.setupAddCharacter')}
                    </button>
                  </div>
                  {setupForm.characters.length === 0 && (
                    <span className="nf-setting-desc">{t('settings.setupCharactersPlaceholder')}</span>
                  )}
                  {setupForm.characters.map((character, index) => (
                    <div className="nf-character-card" key={index}>
                      <div className="nf-character-card-header">
                        <span>{t('settings.setupCharacterCard')} {index + 1}</span>
                        <button
                          type="button"
                          className="nf-setup-remove-btn"
                          onClick={() => setPendingDeleteIndex(index)}
                          disabled={loading || saving}
                          title={t('settings.setupRemoveCharacter')}
                        >
                          {t('settings.setupRemoveCharacter')}
                        </button>
                      </div>
                      <div className="nf-setup-field-row">
                        <label className="nf-setting-label">
                          {t('settings.setupCharacterName')}
                          <input
                            className="nf-setting-input"
                            value={character.name}
                            onChange={(e) => updateCharacter(index, { name: e.target.value })}
                            placeholder={t('settings.setupCharacterNamePlaceholder') as string}
                            disabled={loading || saving}
                          />
                        </label>
                        <label className="nf-setting-label">
                          {t('settings.setupCharacterRole')}
                          <input
                            className="nf-setting-input"
                            value={character.role}
                            onChange={(e) => updateCharacter(index, { role: e.target.value })}
                            placeholder={t('settings.setupCharacterRolePlaceholder') as string}
                            disabled={loading || saving}
                          />
                        </label>
                      </div>
                      <label className="nf-setting-label">
                        {t('settings.setupCharacterDescription')}
                        <textarea
                          className="nf-setup-textarea compact"
                          value={character.description}
                          onChange={(e) => updateCharacter(index, { description: e.target.value })}
                          placeholder={t('settings.setupCharacterDescriptionPlaceholder') as string}
                          spellCheck={false}
                          disabled={loading || saving}
                          rows={3}
                        />
                      </label>
                    </div>
                  ))}
                </div>
                <label className="nf-setting-label nf-setup-field">
                  {t('settings.setupTaboos')}
                  <textarea
                    className="nf-setup-textarea compact"
                    value={setupForm.taboos}
                    onChange={(e) => updateSetup({ taboos: e.target.value })}
                    placeholder={t('settings.setupTaboosPlaceholder') as string}
                    spellCheck={false}
                    disabled={loading || saving}
                    rows={3}
                  />
                </label>
                <label className="nf-setting-label nf-setup-field">
                  {t('settings.setupExtra')}
                  <textarea
                    className="nf-setup-textarea compact"
                    value={setupForm.extra}
                    onChange={(e) => updateSetup({ extra: e.target.value })}
                    placeholder={t('settings.setupExtraPlaceholder') as string}
                    spellCheck={false}
                    disabled={loading || saving}
                    rows={3}
                  />
                </label>
              </div>
            </>
          )}
        </div>

        <div className="nf-setup-footer">
          <button className="nf-btn nf-btn-cancel" onClick={onClose}>{t('confirmModal.cancel')}</button>
          <button className="nf-btn nf-btn-confirm" onClick={saveSetup} disabled={loading || saving || !settings.folderPath}>
            {saving ? t('settings.saving') : t('settings.save')}
          </button>
        </div>

        {pendingDeleteIndex !== null && (
          <div className="nf-setup-confirm-overlay" onClick={() => setPendingDeleteIndex(null)}>
            <div className="nf-setup-confirm" onClick={(e) => e.stopPropagation()}>
              <div className="nf-setup-confirm-title">{t('settings.setupDeleteCharacterTitle')}</div>
              <div className="nf-setup-confirm-body">
                {t('settings.setupDeleteCharacterDesc', {
                  name: setupForm.characters[pendingDeleteIndex]?.name || t('settings.setupUnnamedCharacter'),
                })}
              </div>
              <div className="nf-setup-confirm-actions">
                <button className="nf-btn nf-btn-cancel" onClick={() => setPendingDeleteIndex(null)}>
                  {t('confirmModal.cancel')}
                </button>
                <button className="nf-btn nf-btn-confirm nf-setup-danger-btn" onClick={confirmRemoveCharacter}>
                  {t('settings.setupConfirmDeleteCharacter')}
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
