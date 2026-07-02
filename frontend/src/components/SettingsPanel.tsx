import { useState, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { useApp, useDispatch, DEFAULT_SETTINGS, type AppSettings } from '../context/AppContext';
import { getClient, resetClient } from '../api/client';
import {
  saveBackendUrl,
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
  const { t } = useTranslation();
  const dispatch = useDispatch();
  const [local, setLocal] = useState<AppSettings>({ ...settings });
  const [recentProjects, setRecentProjects] = useState<ReturnType<typeof getRecentProjects>>([]);
  const [llm, setLlm] = useState<LlmConfig>({ ...DEFAULT_LLM });
  const [llmLoading, setLlmLoading] = useState(false);
  const [maskedKey, setMaskedKey] = useState('');
  const [revealing, setRevealing] = useState(false);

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

  if (!open) return null;

  const handleSave = async () => {
    // Persist global settings
    saveBackendUrl(local.backendUrl);

    // Persist per-project settings
    if (local.folderPath) {
      saveProjectConfig(local.folderPath, {
        draftWordCount: local.draftWordCount,
        hintWordCount: local.hintWordCount,
        temperature: local.temperature,
        showConfirm: local.showConfirm,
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
      temperature: cfg.temperature,
      showConfirm: cfg.showConfirm,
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
          <span>⚙️ {t('settings.title')}</span>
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
                      temperature: cfg.temperature,
                      showConfirm: cfg.showConfirm,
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
                <span className="nf-setting-desc">最近使用：</span>
                {recentProjects.slice(0, 8).map((p) => (
                  <div
                    key={p.folderPath}
                    className={`nf-recent-item ${p.folderPath === local.folderPath ? 'active' : ''}`}
                    onClick={() => handleProjectJump(p.folderPath)}
                    title={p.folderPath}
                  >
                    <span className="nf-recent-path">{p.folderPath.split(/[\\/]/).pop() || p.folderPath}</span>
                    <span className="nf-recent-meta">{p.draftWordCount}字 · t={p.temperature}</span>
                    <button
                      className="nf-recent-remove"
                      onClick={(e) => handleRemoveProject(p.folderPath, e)}
                      title="移除"
                    >
                      ✕
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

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
              <div className="nf-setting-toggle" style={{ marginTop: 6 }}>
                <label className="nf-setting-label" style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, cursor: 'pointer', color: 'var(--nf-text-secondary)' }}>
                  <input
                    type="checkbox"
                    checked={llm.auto_complete_url}
                    onChange={(e) => updateLlm({ auto_complete_url: e.target.checked })}
                  />
                  自动补全 /v1/chat/completions
                </label>
              </div>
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
                    title={llm.llm_api_key.includes('****') ? '显示完整 Key' : '隐藏 Key'}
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
              <span className="nf-setting-desc">如 gpt-4o, deepseek-chat, qwen-plus 等</span>
            </label>
            <label className="nf-setting-label">
              Token 换算比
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
              <span className="nf-setting-desc">1 中文字符 ≈ N 个 token（DeepSeek ≈ 0.6，OpenAI ≈ 0.3-0.4）</span>
            </label>

            {/* DeepSeek thinking mode */}
            <div className="nf-setting-subsection">
              <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 8, color: 'var(--nf-text-primary)' }}>
                🧠 DeepSeek 思考模式
              </div>
              <label className="nf-setting-toggle" style={{ marginBottom: 8 }}>
                <input
                  type="checkbox"
                  checked={llm.thinking_enabled}
                  onChange={(e) => updateLlm({ thinking_enabled: e.target.checked })}
                />
                <span>启用思维链推理（deepseek-v4-flash/pro 等模型支持）</span>
              </label>
              {llm.thinking_enabled && (
                <>
                  <label className="nf-setting-label" style={{ marginTop: 4 }}>
                    <span className="nf-setting-desc">推理深度</span>
                    <select
                      className="nf-setting-input"
                      value={llm.reasoning_effort}
                      onChange={(e) => updateLlm({ reasoning_effort: e.target.value })}
                      style={{ marginTop: 4 }}
                    >
                      <option value="low">low — 最小推理</option>
                      <option value="medium">medium — 中等推理</option>
                      <option value="high">high — 深度推理（推荐）</option>
                      <option value="max">max — 极致推理（较慢）</option>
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
                    <div>• temperature / top_p 参数会被模型忽略</div>
                    <div>• 推理 token 和正文共享 max_tokens 预算</div>
                    <div>• 生成速度明显变慢（多一步推理过程）</div>
                    <div>• 提示卡可查看推理过程（🧠 折叠面板）</div>
                    <div>• 草稿文件仅保存正文，不含推理内容</div>
                  </div>
                </>
              )}
            </div>

            {/* ── Token budget ── */}
            <div className="nf-setting-subsection" style={{ marginTop: 12 }}>
              <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 8, color: 'var(--nf-text-primary)' }}>
                📏 Token 预算
              </div>
              <div style={{ display: 'flex', gap: 12 }}>
                <label className="nf-setting-label" style={{ flex: 1 }}>
                  <span className="nf-setting-desc">提示 max_tokens</span>
                  <input
                    type="number"
                    className="nf-setting-input"
                    value={llm.llm_max_tokens}
                    onChange={(e) => updateLlm({ llm_max_tokens: Number(e.target.value) || 2048 })}
                    style={{ marginTop: 2 }}
                  />
                </label>
                <label className="nf-setting-label" style={{ flex: 1 }}>
                  <span className="nf-setting-desc">草稿 max_tokens</span>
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
                安全帽：模型自控长度，此值仅防失控。保存后同步到 .env
              </span>
            </div>

            <div className="nf-setting-test-row">
              <button
                className="nf-btn nf-btn-primary"
                onClick={async () => {
                  setLlmLoading(true);
                  try {
                    const resp = await fetch(`${settings.backendUrl}/api/llm/test`, { method: 'POST' });
                    const data = await resp.json();
                    dispatch({
                      type: 'SET_TOAST',
                      payload: data.status === 'ok' ? `✅ ${data.message}` : `❌ ${data.message}`,
                    });
                  } catch {
                    dispatch({ type: 'SET_TOAST', payload: '❌ 无法连接后端服务' });
                  } finally {
                    setLlmLoading(false);
                    setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 5000);
                  }
                }}
                disabled={llmLoading}
              >
                {llmLoading ? '测试中…' : '🔌 测试连接'}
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
              <span className="nf-setting-desc">NextFrame 后端服务的 URL</span>
            </label>
            <label className="nf-setting-toggle" style={{ marginTop: 10 }}>
              <input
                type="checkbox"
                checked={local.hintStreaming}
                onChange={(e) => update({ hintStreaming: e.target.checked })}
              />
              <span>提示使用流式输出（逐字显示）</span>
            </label>
          </div>

          {/* ── Current project settings ── */}
          {local.folderPath && (
            <div className="nf-setting-section">
              <div className="nf-setting-section-title">
                📝 {t('settings.currentProject')} · {local.folderPath.split(/[\\/]/).pop()}
              </div>

              <label className="nf-setting-label">
                草稿字数：<strong>{local.draftWordCount.toLocaleString()}</strong> 字
                <input
                  type="range"
                  min={500}
                  max={10000}
                  step={100}
                  value={local.draftWordCount}
                  onChange={(e) => update({ draftWordCount: Number(e.target.value) })}
                />
                <span className="nf-setting-desc">500 — 10,000 字</span>
              </label>

              <label className="nf-setting-label">
                温度：<strong>{local.temperature}</strong>
                <input
                  type="range"
                  min={0}
                  max={2.0}
                  step={0.1}
                  value={local.temperature}
                  onChange={(e) => update({ temperature: Number(e.target.value) })}
                />
                <span className="nf-setting-desc">0.0 = 保守 ｜ 2.0 = 狂野</span>
              </label>

              <label className="nf-setting-toggle">
                <input
                  type="checkbox"
                  checked={local.showConfirm}
                  onChange={(e) => update({ showConfirm: e.target.checked })}
                />
                <span>草稿生成前进行确认</span>
              </label>
            </div>
          )}
        </div>

        <div className="nf-settings-footer">
          <button className="nf-btn nf-btn-cancel" onClick={handleReset}>恢复默认</button>
          <button className="nf-btn nf-btn-confirm" onClick={handleSave}>保存</button>
        </div>
      </div>
    </div>
  );
}
