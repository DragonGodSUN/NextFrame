import { useState, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { useApp, useDispatch, DEFAULT_SETTINGS, type AppSettings } from '../context/AppContext';
import { getClient, resetClient } from '../api/client';
import {
  saveGlobalConfig,
  saveProjectConfig,
  getRecentProjects,
  removeProject,
  loadProjectConfig,
} from '../api/projectStore';
import './SettingsPanel.css';

interface Props {
  open: boolean;
  onClose: () => void;
}

interface LlmConfig {
  llm_api_url: string;
  llm_api_key: string;
  llm_model: string;
  token_ratio: number;
  auto_complete_url: boolean;
  thinking_enabled: boolean;
  reasoning_effort: string;
  llm_max_tokens: number;
  llm_draft_max_tokens: number;
  /** True if the key has been modified (not masked) */
  keyModified: boolean;
}

const DEFAULT_LLM: LlmConfig = {
  llm_api_url: 'https://api.deepseek.com/v1/chat/completions',
  llm_api_key: '',
  llm_model: 'deepseek-chat',
  token_ratio: 0.6,
  auto_complete_url: true,
  thinking_enabled: false,
  reasoning_effort: 'high',
  llm_max_tokens: 2048,
  llm_draft_max_tokens: 8192,
  keyModified: false,
};

export function SettingsPanel({ open, onClose }: Props) {
  const { settings } = useApp();
  const { t, i18n } = useTranslation();
  const dispatch = useDispatch();
  const [local, setLocal] = useState<AppSettings>({ ...settings });
  const [recentProjects, setRecentProjects] = useState<ReturnType<typeof getRecentProjects>>([]);
  const [llm, setLlm] = useState<LlmConfig>({ ...DEFAULT_LLM });
  const [llmLoading, setLlmLoading] = useState(false);
  const [maskedKey, setMaskedKey] = useState('');
  const [revealing, setRevealing] = useState(false);
  const [setupRaw, setSetupRaw] = useState('');
  const [setupExists, setSetupExists] = useState(false);
  const [setupLoading, setSetupLoading] = useState(false);

  // Load LLM config from backend when panel opens
  useEffect(() => {
    if (!open) return;
    setLocal({ ...settings });
    setRecentProjects(getRecentProjects());
    setLlmLoading(true);
    getClient(settings.backendUrl)
      .getConfig()
      .then((resp) => {
        const masked = resp.config.llm_api_key || '';
        setMaskedKey(masked);
        setLlm({
          llm_api_url: resp.config.llm_api_url || DEFAULT_LLM.llm_api_url,
          llm_api_key: masked,
          llm_model: resp.config.llm_model || DEFAULT_LLM.llm_model,
          token_ratio: resp.config.token_ratio ?? DEFAULT_LLM.token_ratio,
          auto_complete_url: resp.config.auto_complete_url ?? DEFAULT_LLM.auto_complete_url,
          thinking_enabled: resp.config.thinking_enabled ?? DEFAULT_LLM.thinking_enabled,
          reasoning_effort: resp.config.reasoning_effort || DEFAULT_LLM.reasoning_effort,
          llm_max_tokens: resp.config.llm_max_tokens ?? DEFAULT_LLM.llm_max_tokens,
          llm_draft_max_tokens: resp.config.llm_draft_max_tokens ?? DEFAULT_LLM.llm_draft_max_tokens,
          keyModified: false,
        });
      })
      .catch(() => { /* backend may be offline */ })
      .finally(() => setLlmLoading(false));
  }, [open, settings, settings.backendUrl]);

  // Load project writing-settings (设定.md) when panel opens and a project is open
  useEffect(() => {
    if (!open || !settings.folderPath) {
      setSetupRaw('');
      setSetupExists(false);
      return;
    }
    setSetupLoading(true);
    getClient(settings.backendUrl)
      .getProjectSettings(settings.folderPath, i18n.language)
      .then((resp) => {
        setSetupRaw(resp.raw || '');
        setSetupExists(resp.exists);
      })
      .catch(() => { /* backend offline — leave editor empty */ })
      .finally(() => setSetupLoading(false));
  }, [open, settings.folderPath, settings.backendUrl, i18n.language]);

  if (!open) return null;

  const handleSave = async () => {
    // Persist global settings
    saveGlobalConfig({
      backendUrl: local.backendUrl,
      shortcutKey: local.shortcutKey,
      hintStreaming: local.hintStreaming,
      autoSaveIntervalMin: local.autoSaveIntervalMin,
    });

    // Persist per-project settings
    if (local.folderPath) {
      saveProjectConfig(local.folderPath, {
        draftWordCount: local.draftWordCount,
        hintWordCount: local.hintWordCount,
        temperature: local.temperature,
        showConfirm: local.showConfirm,
        backupIntervalMin: local.backupIntervalMin,
        backupCount: local.backupCount,
        memoryContextMode: local.memoryContextMode,
        memoryStartChapter: local.memoryStartChapter,
      });
    }

    // Persist LLM config to backend
    try {
      await getClient(settings.backendUrl).updateConfig({
        draft_word_count: local.draftWordCount,
        temperature: local.temperature,
        show_confirm: local.showConfirm,
        backend_port: 8001,
        llm_api_url: llm.llm_api_url,
        // Only send actual key if modified; otherwise send masked (backend will preserve)
        llm_api_key: llm.keyModified ? llm.llm_api_key : llm.llm_api_key || '****',
        llm_model: llm.llm_model,
        token_ratio: llm.token_ratio,
        auto_complete_url: llm.auto_complete_url,
        thinking_enabled: llm.thinking_enabled,
        reasoning_effort: llm.reasoning_effort,
        llm_max_tokens: llm.llm_max_tokens,
        llm_draft_max_tokens: llm.llm_draft_max_tokens,
      });
    } catch { /* backend may be offline, skip */ }

    // Persist project writing-settings (设定.md)
    if (local.folderPath) {
      try {
        await getClient(settings.backendUrl)
          .updateProjectSettings(local.folderPath, setupRaw, i18n.language);
        setSetupExists(!!setupRaw.trim());
      } catch { /* backend offline — keep local edit */ }
    }

    dispatch({ type: 'SETTINGS_REPLACE', payload: local });
    resetClient(local.backendUrl);
    onClose();
  };

  const handleReset = () => {
    setLocal({ ...DEFAULT_SETTINGS });
    setLlm({ ...DEFAULT_LLM });
  };

  const handleProjectJump = (folderPath: string) => {
    const cfg = loadProjectConfig(folderPath);
    setLocal((prev) => ({
      ...prev,
      folderPath,
      draftWordCount: cfg.draftWordCount,
      hintWordCount: cfg.hintWordCount,
      temperature: cfg.temperature,
      showConfirm: cfg.showConfirm,
      backupIntervalMin: cfg.backupIntervalMin,
      backupCount: cfg.backupCount,
      memoryContextMode: cfg.memoryContextMode,
      memoryStartChapter: cfg.memoryStartChapter,
    }));
  };

  const handleRemoveProject = (folderPath: string, e: React.MouseEvent) => {
    e.stopPropagation();
    removeProject(folderPath);
    setRecentProjects(getRecentProjects());
  };

  const update = (patch: Partial<AppSettings>) => {
    setLocal((prev) => ({ ...prev, ...patch }));
  };

  const updateLlm = (patch: Partial<LlmConfig>) => {
    setLlm((prev) => ({ ...prev, ...patch }));
  };

  const showKey = !llm.llm_api_key.includes('****') && !!llm.llm_api_key;

  const handleReveal = async () => {
    // Fetch real key from backend
    setRevealing(true);
    try {
      const resp = await getClient(settings.backendUrl).getConfigReveal();
      const realKey = resp.config.llm_api_key || '';
      setLlm((prev) => ({ ...prev, llm_api_key: realKey, keyModified: false }));
    } catch {
      // Fallback: just show what we have
    } finally {
      setRevealing(false);
    }
  };

  const handleHideKey = () => {
    // Revert to masked display
    setLlm((prev) => ({ ...prev, llm_api_key: maskedKey, keyModified: false }));
  };

  return (
    <div className="nf-settings-overlay" onClick={onClose}>
      <div className="nf-settings" onClick={(e) => e.stopPropagation()}>
        <div className="nf-settings-header">
          <span>⚙️ NextFrame {t('settings.settings')}</span>
          <button className="nf-settings-close" onClick={onClose}>✕</button>
        </div>

        <div className="nf-settings-body">
          {/* ── Project selector ── */}
          <div className="nf-setting-section">
            <div className="nf-setting-section-title">📂 {t('settings.project')}</div>

            <label className="nf-setting-label">
              {t('settings.projectPath')}
              <input
                type="text"
                className="nf-setting-input"
                value={local.folderPath}
                onChange={(e) => {
                  const fp = e.target.value;
                  if (fp && fp !== local.folderPath) {
                    const cfg = loadProjectConfig(fp);
                    setLocal((prev) => ({
                      ...prev,
                      folderPath: fp,
                      draftWordCount: cfg.draftWordCount,
                      hintWordCount: cfg.hintWordCount,
                      temperature: cfg.temperature,
                      showConfirm: cfg.showConfirm,
                      backupIntervalMin: cfg.backupIntervalMin,
                      backupCount: cfg.backupCount,
                      memoryContextMode: cfg.memoryContextMode,
                      memoryStartChapter: cfg.memoryStartChapter,
                    }));
                  } else {
                    update({ folderPath: fp });
                  }
                }}
                placeholder="C:\Users\...\my-novel"
              />
            </label>

            {recentProjects.length > 0 && (
              <div className="nf-recent-projects">
                <span className="nf-setting-desc">{t('settings.recentProjects')}：</span>
                {recentProjects.slice(0, 8).map((p) => (
                  <div
                    key={p.folderPath}
                    className={`nf-recent-item ${p.folderPath === local.folderPath ? 'active' : ''}`}
                    onClick={() => handleProjectJump(p.folderPath)}
                    title={p.folderPath}
                  >
                    <span className="nf-recent-path">{p.folderPath.split(/[\\/]/).pop() || p.folderPath}</span>
                    <span className="nf-recent-meta">{p.draftWordCount} · t={p.temperature}</span>
                    <button
                      className="nf-recent-remove"
                      onClick={(e) => handleRemoveProject(p.folderPath, e)}
                      title={t('historyPanel.clear')}
                    >
                      ✕
                    </button>
                  </div>
                ))}
              </div>
            )}

            {/* ── Current project settings (shown when a project is open) ── */}
            {local.folderPath && (
              <>
                <label className="nf-setting-label">
                  {t('settings.draftWordCount')}：<strong>{local.draftWordCount.toLocaleString()}</strong>
                  <input type="range" min={500} max={10000} step={100}
                    value={local.draftWordCount}
                    onChange={(e) => update({ draftWordCount: Number(e.target.value) })} />
                  <span className="nf-setting-desc">{t('settings.draftWordRange')}</span>
                </label>
                <label className="nf-setting-label">
                  {t('settings.temperature')}：<strong>{local.temperature}</strong>
                  <input type="range" min={0} max={2.0} step={0.1}
                    value={local.temperature}
                    onChange={(e) => update({ temperature: Number(e.target.value) })} />
                  <span className="nf-setting-desc">0.0 = {t('settings.tempConservative')} ｜ 2.0 = {t('settings.tempWild')}</span>
                </label>
                <label className="nf-setting-toggle">
                  <input type="checkbox" checked={local.showConfirm}
                    onChange={(e) => update({ showConfirm: e.target.checked })} />
                  <span>{t('settings.confirmBeforeDraft')}</span>
                </label>
              </>
            )}
          </div>

          {/* ── Writing setup (设定.md) — injected into draft / memory context ── */}
          {local.folderPath && (
            <div className="nf-setting-section">
              <div className="nf-setting-section-title">
                ✍️ {t('settings.setupTitle')}
                {setupExists && <span className="nf-setup-badge">{t('settings.setupActive')}</span>}
              </div>
              <span className="nf-setting-desc">{t('settings.setupDesc')}</span>
              <textarea
                className="nf-setup-editor"
                value={setupRaw}
                onChange={(e) => setSetupRaw(e.target.value)}
                placeholder={t('settings.setupPlaceholder') as string}
                spellCheck={false}
                disabled={setupLoading}
                rows={10}
              />
            </div>
          )}

          {/* ── LLM Connection ── */}
          <div className="nf-setting-section">
            <div className="nf-setting-section-title">🔌 {t('settings.llmConnection')}</div>

            <label className="nf-setting-label">
              {t('settings.apiUrl')}
              <input
                type="text"
                className="nf-setting-input"
                value={llm.llm_api_url}
                onChange={(e) => updateLlm({ llm_api_url: e.target.value })}
                onBlur={() => {
                  if (!llm.auto_complete_url) return;
                  // Auto-complete /v1/chat/completions when user leaves the field
                  const url = llm.llm_api_url.trim().replace(/\/+$/, '');
                  if (!url) return;
                  if (url.endsWith('/chat/completions')) return;
                  const normalized = url.endsWith('/v1')
                    ? url + '/chat/completions'
                    : url + '/v1/chat/completions';
                  if (normalized !== llm.llm_api_url) {
                    updateLlm({ llm_api_url: normalized });
                  }
                }}
                placeholder="https://api.openai.com/v1/chat/completions"
                disabled={llmLoading}
              />
              <label className="nf-setting-toggle" style={{ marginTop: 6 }}>
                <input
                  type="checkbox"
                  checked={llm.auto_complete_url}
                  onChange={(e) => updateLlm({ auto_complete_url: e.target.checked })}
                />
                <span>{t('settings.autoCompleteUrl')}</span>
              </label>
            </label>

            <label className="nf-setting-label">
              {t('settings.apiKey')}
              <div className="nf-setting-input-row">
                <input
                  type={showKey ? 'text' : 'password'}
                  className="nf-setting-input nf-setting-input-key"
                  value={llm.llm_api_key}
                  onChange={(e) => updateLlm({ llm_api_key: e.target.value, keyModified: true })}
                  placeholder="sk-..."
                  disabled={llmLoading}
                />
                {llm.llm_api_key && (
                  <button
                    className="nf-setting-input-btn"
                    onClick={() => {
                      if (llm.llm_api_key.includes('****')) {
                        // Currently masked → reveal
                        handleReveal();
                      } else if (llm.llm_api_key === maskedKey) {
                        // Same as masked → still reveal (edge case)
                        handleReveal();
                      } else {
                        // Showing real key → hide back to masked
                        handleHideKey();
                      }
                    }}
                    title={llm.llm_api_key.includes('****') ? t('settings.showKey') : t('settings.hideKey')}
                    disabled={revealing}
                  >
                    {revealing ? '⏳' : llm.llm_api_key.includes('****') ? '👁️' : '🙈'}
                  </button>
                )}
              </div>
              <span className="nf-setting-desc">{t('settings.apiKeyDesc')}</span>
            </label>

            <label className="nf-setting-label">
              {t('settings.modelName')}
              <input
                type="text"
                className="nf-setting-input"
                value={llm.llm_model}
                onChange={(e) => updateLlm({ llm_model: e.target.value })}
                placeholder="gpt-4o"
                disabled={llmLoading}
              />
              <span className="nf-setting-desc">{t('settings.modelDesc')}</span>
            </label>
            <label className="nf-setting-label">
              {t('settings.tokenRatio')}
              <div className="nf-setting-input-row">
                <input
                  type="range"
                  min="0.2"
                  max="2.0"
                  step="0.1"
                  value={llm.token_ratio}
                  onChange={(e) => updateLlm({ token_ratio: parseFloat(e.target.value) })}
                  className="nf-setting-slider"
                />
                <span className="nf-setting-slider-value">{llm.token_ratio.toFixed(1)}</span>
              </div>
              <span className="nf-setting-desc">{t('settings.tokenRatioDesc')}</span>
            </label>

            {/* DeepSeek thinking mode */}
            <div className="nf-setting-subsection">
              <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 8, color: 'var(--nf-text-primary)' }}>
                🧠 {t('settings.thinking')}
              </div>
              <label className="nf-setting-toggle" style={{ marginBottom: 8 }}>
                <input
                  type="checkbox"
                  checked={llm.thinking_enabled}
                  onChange={(e) => updateLlm({ thinking_enabled: e.target.checked })}
                />
                <span>{t('settings.thinkingToggle')}</span>
              </label>
              {llm.thinking_enabled && (
                <>
                  <label className="nf-setting-label" style={{ marginTop: 4 }}>
                    <span className="nf-setting-desc">{t('settings.reasoningEffort')}</span>
                    <select
                      className="nf-setting-input"
                      value={llm.reasoning_effort}
                      onChange={(e) => updateLlm({ reasoning_effort: e.target.value })}
                      style={{ marginTop: 4 }}
                    >
                      <option value="low">{t('settings.reasoningLow')}</option>
                      <option value="medium">{t('settings.reasoningMedium')}</option>
                      <option value="high">{t('settings.reasoningHigh')}</option>
                      <option value="max">{t('settings.reasoningMax')}</option>
                    </select>
                  </label>
                  <div style={{
                    marginTop: 8, padding: '8px 10px',
                    background: 'var(--nf-bg)', borderRadius: 4,
                    borderLeft: '3px solid var(--nf-accent)',
                    fontSize: 11, lineHeight: 1.6, color: 'var(--nf-text-faint)'
                  }}>
                    <div style={{ fontWeight: 600, marginBottom: 4, color: 'var(--nf-accent)' }}>
                      ⚠️ {t('settings.thinkingWarning')}
                    </div>
                    <div>• {t('settings.thinkingEffect1')}</div>
                    <div>• {t('settings.thinkingEffect2')}</div>
                    <div>• {t('settings.thinkingEffect3')}</div>
                    <div>• {t('settings.thinkingEffect4')}</div>
                    <div>• {t('settings.thinkingEffect5')}</div>
                  </div>
                </>
              )}
            </div>

            {/* ── Token budget ── */}
            <div className="nf-setting-subsection" style={{ marginTop: 12 }}>
              <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 8, color: 'var(--nf-text-primary)' }}>
                📏 {t('settings.tokenBudget')}
              </div>
              <div style={{ display: 'flex', gap: 12 }}>
                <label className="nf-setting-label" style={{ flex: 1 }}>
                  <span className="nf-setting-desc">{t('settings.hintMaxTokens')}</span>
                  <input
                    type="number"
                    className="nf-setting-input"
                    value={llm.llm_max_tokens}
                    onChange={(e) => updateLlm({ llm_max_tokens: Number(e.target.value) || 2048 })}
                    style={{ marginTop: 2 }}
                  />
                </label>
                <label className="nf-setting-label" style={{ flex: 1 }}>
                  <span className="nf-setting-desc">{t('settings.draftMaxTokens')}</span>
                  <input
                    type="number"
                    className="nf-setting-input"
                    value={llm.llm_draft_max_tokens}
                    onChange={(e) => updateLlm({ llm_draft_max_tokens: Number(e.target.value) || 8192 })}
                    style={{ marginTop: 2 }}
                  />
                </label>
              </div>
              <span className="nf-setting-desc" style={{ marginTop: 4, display: 'block' }}>
                {t('settings.tokenBudgetDesc')}
              </span>
            </div>

            <div className="nf-setting-test-row">
              <button
                className="nf-btn nf-btn-primary"
                onClick={async () => {
                  setLlmLoading(true);
                  try {
                    const resp = await fetch(`${settings.backendUrl}/api/llm/test?lang=${encodeURIComponent(i18n.language)}`, { method: 'POST' });
                    const data = await resp.json();
                    dispatch({
                      type: 'SET_TOAST',
                      payload: data.status === 'ok' ? `✅ ${data.message}` : `❌ ${data.message}`,
                    });
                  } catch {
                    dispatch({ type: 'SET_TOAST', payload: '❌ ' + t('toast.backendFailed') });
                  } finally {
                    setLlmLoading(false);
                    setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 5000);
                  }
                }}
                disabled={llmLoading}
              >
                {llmLoading ? t('settings.testing') : '🔌 ' + t('settings.testConnection')}
              </button>
            </div>
          </div>

          {/* ── General settings ── */}
          <div className="nf-setting-section">
            <div className="nf-setting-section-title">🔧 {t('settings.general')}</div>

            <label className="nf-setting-label">
              {t('settings.backendUrl')}
              <input
                type="text"
                className="nf-setting-input"
                value={local.backendUrl}
                onChange={(e) => update({ backendUrl: e.target.value })}
                placeholder="http://127.0.0.1:8001"
              />
              <span className="nf-setting-desc">{t('settings.backendUrlDesc')}</span>
            </label>
            <label className="nf-setting-label" style={{ marginTop: 10 }}>
              <span className="nf-setting-desc">{t('settings.shortcutKey')}</span>
              <input
                type="text"
                className="nf-setting-input"
                value={local.shortcutKey}
                onKeyDown={(e) => {
                  e.preventDefault();
                  const key = e.key === ' ' ? 'Space' : e.key.length === 1 ? e.key.toUpperCase() : e.key;
                  if (key && key !== 'Tab' && key !== 'Escape') {
                    update({ shortcutKey: key });
                  }
                }}
                placeholder="F2"
                readOnly
                style={{ marginTop: 2, cursor: 'pointer', width: 100 }}
              />
            </label>
            <label className="nf-setting-toggle" style={{ marginTop: 10 }}>
              <input
                type="checkbox"
                checked={local.hintStreaming}
                onChange={(e) => update({ hintStreaming: e.target.checked })}
              />
              <span>{t('settings.hintStreaming')}</span>
            </label>

            {/* ── Memory-bank settings ── */}
            <div className="nf-setting-subsection" style={{ marginTop: 12 }}>
              <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 6, color: 'var(--nf-text-primary)' }}>
                📚 {t('toolbar.memory')}
              </div>
              <label className="nf-setting-label">
                <span className="nf-setting-desc">{t('quickParams.memoryStartChapter')}</span>
                <input type="number" className="nf-setting-input"
                  value={local.memoryStartChapter}
                  onChange={(e) => update({ memoryStartChapter: Math.max(1, Math.min(50, Number(e.target.value) || 1)) })}
                  min={1} max={50} style={{ marginTop: 2, width: 60 }} />
                <span style={{ fontSize: 11, color: 'var(--nf-text-faint)', marginTop: 2, display: 'block' }}>
                  {local.memoryStartChapter === 1
                    ? t('quickParams.memoryFromStart')
                    : t('quickParams.memoryFromChapter', { n: local.memoryStartChapter })}
                </span>
              </label>
              <div style={{ marginTop: 8 }}>
                <span style={{ fontSize: 12, color: 'var(--nf-text-secondary)', marginBottom: 4, display: 'block' }}>{t('quickParams.memoryContextLabel')}</span>
                <div style={{ display: 'flex', gap: 0 }}>
                  <button
                    className={`nf-mode-btn ${local.memoryContextMode === 'end' ? 'active' : ''}`}
                    onClick={(e) => { e.preventDefault(); update({ memoryContextMode: 'end' }); }}
                    style={{ borderRadius: '4px 0 0 4px', flex: 1, textAlign: 'center', fontSize: 12 }}
                  >
                    📄 {t('quickParams.memoryContextEnd')}
                  </button>
                  <button
                    className={`nf-mode-btn ${local.memoryContextMode === 'cursor' ? 'active' : ''}`}
                    onClick={(e) => { e.preventDefault(); update({ memoryContextMode: 'cursor' }); }}
                    style={{ borderRadius: '0 4px 4px 0', flex: 1, textAlign: 'center', fontSize: 12, borderLeft: 'none' }}
                  >
                    📍 {t('quickParams.memoryContextCursor')}
                  </button>
                </div>
              </div>
            </div>

            {/* ── Backup settings ── */}
            <div className="nf-setting-subsection" style={{ marginTop: 12 }}>
              <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 6, color: 'var(--nf-text-primary)' }}>
                💾 {t('settings.backup')}
              </div>
              <div style={{ display: 'flex', gap: 12 }}>
                <label className="nf-setting-label" style={{ flex: 1 }}>
                  <span className="nf-setting-desc">{t('settings.autoSaveInterval')}</span>
                  <input type="number" className="nf-setting-input"
                    value={local.autoSaveIntervalMin}
                    onChange={(e) => update({ autoSaveIntervalMin: Number(e.target.value) || 0 })}
                    min={0} max={120} style={{ marginTop: 2 }} />
                </label>
                <label className="nf-setting-label" style={{ flex: 1 }}>
                  <span className="nf-setting-desc">{t('settings.backupInterval')}</span>
                  <input type="number" className="nf-setting-input"
                    value={local.backupIntervalMin}
                    onChange={(e) => update({ backupIntervalMin: Number(e.target.value) || 0 })}
                    min={0} max={1440} style={{ marginTop: 2 }} />
                </label>
              </div>
              <label className="nf-setting-label">
                <span className="nf-setting-desc">{t('settings.backupCount')}</span>
                <input type="number" className="nf-setting-input"
                  value={local.backupCount}
                  onChange={(e) => update({ backupCount: Number(e.target.value) || 10 })}
                  min={1} max={100} style={{ marginTop: 2, width: 80 }} />
              </label>
              <button className="nf-btn nf-btn-primary" style={{ marginTop: 6 }}
                onClick={async () => {
                  if (!settings.folderPath) return;
                  try {
                    await fetch(`${settings.backendUrl}/api/backup/create`, {
                      method: 'POST',
                      headers: { 'Content-Type': 'application/json' },
                      body: JSON.stringify({ folder_path: settings.folderPath, keep_count: local.backupCount }),
                    });
                    dispatch({ type: 'SET_TOAST', payload: { key: 'settings.backupDone' } });
                  } catch {
                    dispatch({ type: 'SET_TOAST', payload: { key: 'hintCard.error' } });
                  }
                  setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 2000);
                }}
              >{t('settings.backupNow')}</button>
            </div>
          </div>
        </div>

        <div className="nf-settings-footer">
          <button className="nf-btn nf-btn-cancel" onClick={handleReset}>{t('settings.reset')}</button>
          <button className="nf-btn nf-btn-confirm" onClick={handleSave}>{t('settings.save')}</button>
        </div>
      </div>
    </div>
  );
}
