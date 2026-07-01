import { useState, useEffect } from 'react';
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
  /** True if the key has been modified (not masked) */
  keyModified: boolean;
}

const DEFAULT_LLM: LlmConfig = {
  llm_api_url: 'https://api.deepseek.com/v1/chat/completions',
  llm_api_key: '',
  llm_model: 'deepseek-chat',
  keyModified: false,
};

export function SettingsPanel({ open, onClose }: Props) {
  const { settings } = useApp();
  const dispatch = useDispatch();
  const [local, setLocal] = useState<AppSettings>({ ...settings });
  const [recentProjects, setRecentProjects] = useState<ReturnType<typeof getRecentProjects>>([]);
  const [llm, setLlm] = useState<LlmConfig>({ ...DEFAULT_LLM });
  const [llmLoading, setLlmLoading] = useState(false);

  // Load LLM config from backend when panel opens
  useEffect(() => {
    if (!open) return;
    setLocal({ ...settings });
    setRecentProjects(getRecentProjects());
    setLlmLoading(true);
    getClient(settings.backendUrl)
      .getConfig()
      .then((resp) => {
        setLlm({
          llm_api_url: resp.config.llm_api_url || DEFAULT_LLM.llm_api_url,
          llm_api_key: resp.config.llm_api_key || '',
          llm_model: resp.config.llm_model || DEFAULT_LLM.llm_model,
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
        hintTokens: local.hintTokens,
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

  const showKey = llm.llm_api_key && !llm.llm_api_key.includes('****');

  return (
    <div className="nf-settings-overlay" onClick={onClose}>
      <div className="nf-settings" onClick={(e) => e.stopPropagation()}>
        <div className="nf-settings-header">
          <span>⚙️ "下一帧" 设置</span>
          <button className="nf-settings-close" onClick={onClose}>✕</button>
        </div>

        <div className="nf-settings-body">
          {/* ── Project selector ── */}
          <div className="nf-setting-section">
            <div className="nf-setting-section-title">📂 项目</div>

            <label className="nf-setting-label">
              项目文件夹路径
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
            <div className="nf-setting-section-title">🔌 LLM 连接</div>

            <label className="nf-setting-label">
              API 地址
              <input
                type="text"
                className="nf-setting-input"
                value={llm.llm_api_url}
                onChange={(e) => updateLlm({ llm_api_url: e.target.value })}
                placeholder="https://api.deepseek.com/v1/chat/completions"
                disabled={llmLoading}
              />
              <span className="nf-setting-desc">OpenAI 兼容的 Chat Completions 端点</span>
            </label>

            <label className="nf-setting-label">
              API Key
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
                      if (showKey) {
                        // back to masked
                        updateLlm({ llm_api_key: llm.llm_api_key, keyModified: false });
                      }
                    }}
                    title={showKey ? '隐藏' : ''}
                  >
                    {showKey ? '🙈' : '👁️'}
                  </button>
                )}
              </div>
              <span className="nf-setting-desc">保存在本地，仅通过后端发出</span>
            </label>

            <label className="nf-setting-label">
              模型名称
              <input
                type="text"
                className="nf-setting-input"
                value={llm.llm_model}
                onChange={(e) => updateLlm({ llm_model: e.target.value })}
                placeholder="deepseek-chat"
                disabled={llmLoading}
              />
              <span className="nf-setting-desc">如 deepseek-chat, gpt-4o, claude-3-opus 等</span>
            </label>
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
            <div className="nf-setting-section-title">🔧 通用</div>

            <label className="nf-setting-label">
              后端服务地址
              <input
                type="text"
                className="nf-setting-input"
                value={local.backendUrl}
                onChange={(e) => update({ backendUrl: e.target.value })}
                placeholder="http://127.0.0.1:8001"
              />
              <span className="nf-setting-desc">NextFrame 后端服务的 URL</span>
            </label>
          </div>

          {/* ── Current project settings ── */}
          {local.folderPath && (
            <div className="nf-setting-section">
              <div className="nf-setting-section-title">
                📝 当前项目 · {local.folderPath.split(/[\\/]/).pop()}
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
                <span>生成前显示确认单</span>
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
