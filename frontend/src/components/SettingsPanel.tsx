import { useState, useEffect, useRef, useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { useApp, useDispatch, DEFAULT_SETTINGS, type AppSettings } from '../context/AppContext';
import { getClient, resetClient } from '../api/client';
import { BALL_MAX_SIZE, BALL_MIN_SIZE, BALL_SIZE_STEP, clampBallSize } from '../api/ballSize';
import { comboFromKeydown } from '../api/hotkey';
import {
  BackupApiError,
  createBackup,
  formatBackupSize,
  formatBackupTime,
  listBackups,
  restoreBackup,
  type BackupEntry,
} from '../api/backup';
import {
  saveGlobalConfig,
  saveProjectConfig,
  getRecentProjects,
  removeProject,
  loadProjectConfig,
} from '../api/projectStore';
import { NoRegretModal } from './NoRegretModal';
import './SettingsPanel.css';

interface Props {
  open: boolean;
  onClose: () => void;
  /**
   * Optional section to scroll to (and briefly flash) once the panel opens —
   * the 🪝 quick panel's 「完整设置 →」 passes `'attach'` so the 挂载运行
   * block is in view instead of the panel opening at the top.
   */
  focusSection?: 'attach' | null;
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

/** 挂载运行 (attach): global-hotkey prediction in any document tool. */
interface AttachConfig {
  attach_enabled: boolean;
  attach_hotkey: string;
  attach_mode: string;
  attach_word_count: number;
  attach_temperature: number;
  attach_copy_delay: number;
  attach_save_folder: string;
  attach_theme: string;
  attach_ball_enabled: boolean;
  attach_ball_size: number;
  attach_ball_pack: string;
  attach_ball_intensity: number;
  attach_ball_glitch: boolean;
  attach_ball_renderer: string;
  attach_ball_glow: number;
  attach_context: string;
  attach_scrap_enabled: boolean;
  attach_scrap_capacity: number;
  attach_context_chars: number;
}

const DEFAULT_ATTACH: AttachConfig = {
  attach_enabled: false, // privacy: off until explicitly confirmed on
  attach_hotkey: 'f2',
  attach_mode: 'hint',
  attach_word_count: 100,
  attach_temperature: 1.2,
  attach_copy_delay: 0.25,
  attach_save_folder: '',
  attach_theme: 'dark',
  attach_ball_enabled: true,
  attach_ball_size: 72,
  attach_ball_pack: 'fairy-eye',
  attach_ball_intensity: 1.0,
  attach_ball_glitch: true,
  attach_ball_renderer: 'auto',
  attach_ball_glow: 1.0,
  attach_context: 'selection',
  attach_scrap_enabled: true,
  attach_scrap_capacity: 100,
  attach_context_chars: 0, // 0 = send the full captured prefix
};

export function SettingsPanel({ open, onClose, focusSection = null }: Props) {
  const { settings } = useApp();
  const { t, i18n } = useTranslation();
  const dispatch = useDispatch();
  const [local, setLocal] = useState<AppSettings>({ ...settings });
  const [recentProjects, setRecentProjects] = useState<ReturnType<typeof getRecentProjects>>([]);
  const [llm, setLlm] = useState<LlmConfig>({ ...DEFAULT_LLM });
  const [attach, setAttach] = useState<AttachConfig>({ ...DEFAULT_ATTACH });
  const [packs, setPacks] = useState<Array<{ id: string; label: string; label_en: string }>>([]);
  const [llmLoading, setLlmLoading] = useState(false);
  const [maskedKey, setMaskedKey] = useState('');
  const [revealing, setRevealing] = useState(false);
  // 开启挂载运行前的隐私确认弹窗（关闭无需确认）。
  const [attachConfirmOpen, setAttachConfirmOpen] = useState(false);
  // 关闭「落子无悔」需确认（与编辑器工具条同一条规则，防止绕过摩擦）。
  const [noRegretConfirmOpen, setNoRegretConfirmOpen] = useState(false);
  // 备份历史（面板打开时读取项目 _backups 目录，供恢复）
  const [backups, setBackups] = useState<BackupEntry[]>([]);
  const [backupsLoading, setBackupsLoading] = useState(false);
  const [backupsError, setBackupsError] = useState<string | null>(null);
  const [creatingBackup, setCreatingBackup] = useState(false);
  const [restoringName, setRestoringName] = useState<string | null>(null);
  const [restoreTarget, setRestoreTarget] = useState<BackupEntry | null>(null);
  const backupLoadSeq = useRef(0);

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
        setAttach({
          attach_enabled: resp.config.attach_enabled ?? DEFAULT_ATTACH.attach_enabled,
          attach_hotkey: resp.config.attach_hotkey || DEFAULT_ATTACH.attach_hotkey,
          attach_mode: resp.config.attach_mode || DEFAULT_ATTACH.attach_mode,
          attach_word_count: resp.config.attach_word_count ?? DEFAULT_ATTACH.attach_word_count,
          attach_temperature: resp.config.attach_temperature ?? DEFAULT_ATTACH.attach_temperature,
          attach_copy_delay: resp.config.attach_copy_delay ?? DEFAULT_ATTACH.attach_copy_delay,
          attach_save_folder: resp.config.attach_save_folder ?? DEFAULT_ATTACH.attach_save_folder,
          attach_theme: resp.config.attach_theme || DEFAULT_ATTACH.attach_theme,
          attach_ball_enabled: resp.config.attach_ball_enabled ?? DEFAULT_ATTACH.attach_ball_enabled,
          attach_ball_size: clampBallSize(
            resp.config.attach_ball_size ?? DEFAULT_ATTACH.attach_ball_size,
          ),
          attach_ball_pack: resp.config.attach_ball_pack || DEFAULT_ATTACH.attach_ball_pack,
          attach_ball_intensity:
            resp.config.attach_ball_intensity ?? DEFAULT_ATTACH.attach_ball_intensity,
          attach_ball_glitch:
            resp.config.attach_ball_glitch ?? DEFAULT_ATTACH.attach_ball_glitch,
          attach_ball_renderer:
            resp.config.attach_ball_renderer || DEFAULT_ATTACH.attach_ball_renderer,
          attach_ball_glow:
            resp.config.attach_ball_glow ?? DEFAULT_ATTACH.attach_ball_glow,
          attach_context: resp.config.attach_context || DEFAULT_ATTACH.attach_context,
          attach_scrap_enabled: resp.config.attach_scrap_enabled ?? DEFAULT_ATTACH.attach_scrap_enabled,
          attach_scrap_capacity: resp.config.attach_scrap_capacity ?? DEFAULT_ATTACH.attach_scrap_capacity,
          attach_context_chars: resp.config.attach_context_chars ?? DEFAULT_ATTACH.attach_context_chars,
        });
      })
      .catch(() => { /* backend may be offline */ })
      .finally(() => setLlmLoading(false));

    getClient(settings.backendUrl)
      .getAttachPacks()
      .then((resp) => setPacks(resp.packs))
      .catch(() => setPacks([]));
  }, [open, settings, settings.backendUrl]);

  // 「完整设置 →」从快捷面板跳进来时，把挂载区滚进视野并闪两秒——
  // 面板很长，靠用户自己找会以为跳错了地方。
  const sectionFlashTimer = useRef<number | null>(null);
  useEffect(() => {
    if (!open || focusSection !== 'attach') return;
    const timer = window.setTimeout(() => {
      const el = document.getElementById('nf-settings-attach');
      if (!el) return;
      el.scrollIntoView({ block: 'start', behavior: 'smooth' });
      el.classList.add('nf-setting-section-focus');
      if (sectionFlashTimer.current !== null) window.clearTimeout(sectionFlashTimer.current);
      sectionFlashTimer.current = window.setTimeout(() => {
        el.classList.remove('nf-setting-section-focus');
        sectionFlashTimer.current = null;
      }, 2000);
    }, 60); // 等面板完成首帧布局再滚，否则目标位置还没算出来
    return () => window.clearTimeout(timer);
  }, [open, focusSection]);

  // 把 BackupApiError 映射成可展示的文案：后端 detail 直接展示（HTTP 错误），
  // 网络失败/畸形响应则用本地化兜底，避免把英文技术文案漏给用户。
  const describeBackupError = useCallback(
    (err: unknown): string => {
      if (err instanceof BackupApiError) {
        if (err.kind === 'http') {
          return err.detail ?? t('settings.backupHttpError', { status: err.status });
        }
        if (err.kind === 'malformed') return t('settings.backupBadResponse');
      }
      return t('toast.backendFailed');
    },
    [t],
  );

  // 读取当前项目（settings.folderPath）的备份列表；过期请求用序号丢弃，避免
  // 面板关闭或路径切换后旧响应覆盖新状态。
  const loadBackups = useCallback(async () => {
    const seq = ++backupLoadSeq.current;
    const folderPath = settings.folderPath;
    if (!folderPath) {
      setBackups([]);
      setBackupsError(null);
      setBackupsLoading(false);
      return;
    }
    setBackupsLoading(true);
    setBackupsError(null);
    try {
      const result = await listBackups(settings.backendUrl, folderPath);
      if (seq !== backupLoadSeq.current) return;
      setBackups(result.backups);
    } catch (err) {
      if (seq !== backupLoadSeq.current) return;
      setBackups([]);
      setBackupsError(describeBackupError(err));
    } finally {
      if (seq === backupLoadSeq.current) setBackupsLoading(false);
    }
  }, [settings.backendUrl, settings.folderPath, describeBackupError]);

  // 面板打开且有项目路径时自动加载；关闭时作废在途请求并清掉待确认的恢复目标，
  // 免得下次打开还弹着上次的确认框。
  useEffect(() => {
    if (!open) {
      backupLoadSeq.current += 1;
      setBackups([]);
      setBackupsError(null);
      setBackupsLoading(false);
      setRestoreTarget(null);
      return;
    }
    void loadBackups();
    return () => {
      backupLoadSeq.current += 1;
    };
  }, [open, loadBackups]);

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
        hintContextLimit: local.hintContextLimit,
        noRegretMode: local.noRegretMode,
        noRegretQuota: local.noRegretQuota,
        setupPrefixHint: local.setupPrefixHint,
        setupPrefixMemory: local.setupPrefixMemory,
        setupPrefixDraft: local.setupPrefixDraft,
      });
    }

    // Persist LLM config to backend.
    // PATCH, not PUT: the panel can stay open a long time while edits happen
    // elsewhere (🪝 quick panel, floating-ball menu). A whole-snapshot PUT
    // would silently revert those; a merge makes only these fields win.
    try {
      await getClient(settings.backendUrl).patchConfig({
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
        ...attach,
      });
    } catch { /* backend may be offline, skip */ }

    dispatch({ type: 'SETTINGS_REPLACE', payload: local });
    resetClient(local.backendUrl);
    onClose();
  };

  const handleReset = () => {
    setLocal({ ...DEFAULT_SETTINGS });
    setLlm({ ...DEFAULT_LLM });
    setAttach({ ...DEFAULT_ATTACH });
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
      hintContextLimit: cfg.hintContextLimit,
      noRegretMode: cfg.noRegretMode,
      noRegretQuota: cfg.noRegretQuota,
      setupPrefixHint: cfg.setupPrefixHint,
      setupPrefixMemory: cfg.setupPrefixMemory,
      setupPrefixDraft: cfg.setupPrefixDraft,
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

  const updateAttach = (patch: Partial<AttachConfig>) => {
    setAttach((prev) => ({ ...prev, ...patch }));
  };

  // Enabling attach is a privacy-relevant decision (global hotkey +
  // clipboard capture), so it asks first; turning it off is immediate.
  const handleAttachEnabledChange = (checked: boolean) => {
    if (checked && !attach.attach_enabled) {
      setAttachConfirmOpen(true);
    } else {
      updateAttach({ attach_enabled: checked });
    }
  };

  // 挂载热键：直接按键采集，输出 keyboard 库的组合串（如 alt+f2）。
  const handleAttachHotkeyKeyDown = (e: React.KeyboardEvent) => {
    e.preventDefault();
    // Do not let the recording also trigger the app's own Ctrl+S / Ctrl+H.
    e.stopPropagation();
    const combo = comboFromKeydown(e);
    if (combo) updateAttach({ attach_hotkey: combo });
  };

  // 「落子无悔」：关闭方向必须先过确认弹窗（开启直接落 local，随「保存」持久化）。
  const handleNoRegretChange = (checked: boolean) => {
    if (!checked && local.noRegretMode) {
      setNoRegretConfirmOpen(true);
    } else {
      update({ noRegretMode: checked });
    }
  };

  const handleNoRegretConfirmClose = () => {
    setNoRegretConfirmOpen(false);
    update({ noRegretMode: false });
  };

  const showToast = (message: string, ms = 5000) => {
    dispatch({ type: 'SET_TOAST', payload: message });
    setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), ms);
  };

  // i18n-key 形式的 toast：可带插值，Toast 渲染时按当前语言翻译。
  const showToastKey = (
    key: string,
    values?: Record<string, string | number>,
    ms = 5000,
  ) => {
    dispatch({ type: 'SET_TOAST', payload: { key, values } });
    setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), ms);
  };

  const handleCreateBackup = async () => {
    if (!settings.folderPath || creatingBackup || restoringName !== null) return;
    setCreatingBackup(true);
    try {
      await createBackup(settings.backendUrl, settings.folderPath, local.backupCount);
      showToastKey('settings.backupDone', undefined, 3000);
      await loadBackups();
    } catch (err) {
      showToastKey('settings.backupCreateFailed', { error: describeBackupError(err) }, 6000);
    } finally {
      setCreatingBackup(false);
    }
  };

  const handleRestoreConfirm = async () => {
    const target = restoreTarget;
    if (!target || !settings.folderPath || restoringName !== null) return;
    setRestoringName(target.name);
    try {
      const result = await restoreBackup(settings.backendUrl, settings.folderPath, target.name);
      setRestoreTarget(null);
      if (result.safety_backup) {
        showToastKey(
          'settings.backupRestoredSafety',
          { count: result.restored, safety: result.safety_backup },
          7000,
        );
      } else {
        showToastKey('settings.backupRestored', { count: result.restored }, 6000);
      }
      await loadBackups();
    } catch (err) {
      setRestoreTarget(null);
      showToastKey('settings.backupRestoreFailed', { error: describeBackupError(err) }, 7000);
    } finally {
      setRestoringName(null);
    }
  };

  const handleAttachTest = async () => {
    try {
      const resp = await fetch(`${settings.backendUrl}/api/attach/trigger`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      });
      const data = await resp.json();
      const key =
        data.status === 'accepted'
          ? 'settings.attachTestAccepted'
          : data.status === 'busy'
            ? 'settings.attachTestBusy'
            : 'settings.attachTestDisabled';
      showToast(t(key));
    } catch {
      showToast(t('settings.attachTestFailed'));
    }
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
                      hintContextLimit: cfg.hintContextLimit,
                      setupPrefixHint: cfg.setupPrefixHint,
                      setupPrefixMemory: cfg.setupPrefixMemory,
                      setupPrefixDraft: cfg.setupPrefixDraft,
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
                <label className="nf-setting-label">
                  {t('settings.hintContextLimit')}：<strong>
                    {local.hintContextLimit === 0 ? t('settings.hintContextAll') : local.hintContextLimit.toLocaleString()}
                  </strong>
                  <input type="range" min={0} max={20000} step={1000}
                    value={local.hintContextLimit}
                    onChange={(e) => update({ hintContextLimit: Number(e.target.value) })} />
                  <span className="nf-setting-desc">{t('settings.hintContextLimitDesc')}</span>
                </label>
                <label className="nf-setting-toggle">
                  <input type="checkbox" checked={local.showConfirm}
                    onChange={(e) => update({ showConfirm: e.target.checked })} />
                  <span>{t('settings.confirmBeforeDraft')}</span>
                </label>
                <label className="nf-setting-toggle">
                  <input type="checkbox" checked={local.noRegretMode}
                    onChange={(e) => handleNoRegretChange(e.target.checked)} />
                  <span>{t('settings.noRegretMode')}</span>
                </label>
                <span className="nf-setting-desc" style={{ display: 'block', margin: '-6px 0 8px 2px' }}>
                  {t('settings.noRegretModeDesc')}
                </span>
                <label className="nf-setting-label">
                  {t('settings.noRegretQuota')}：<strong>
                    {local.noRegretQuota === 0 ? t('settings.noRegretQuotaOff') : local.noRegretQuota.toLocaleString()}
                  </strong>
                  <input type="range" min={0} max={500} step={10}
                    value={local.noRegretQuota}
                    onChange={(e) => update({ noRegretQuota: Number(e.target.value) })} />
                  <span className="nf-setting-desc">{t('settings.noRegretQuotaDesc')}</span>
                </label>
              </>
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
                    background: 'var(--nf-bg)', borderRadius: 8,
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

          {/* ── 挂载运行 (attach) ── */}
          <div className="nf-setting-section" id="nf-settings-attach">
            <div className="nf-setting-section-title">🪝 {t('settings.attach')}</div>
            <span className="nf-setting-desc">{t('settings.attachDesc')}</span>

            <div className="nf-setting-warning">⚠️ {t('settings.attachWarning')}</div>

            <label className="nf-setting-toggle" style={{ marginTop: 10 }}>
              <input
                type="checkbox"
                checked={attach.attach_enabled}
                onChange={(e) => handleAttachEnabledChange(e.target.checked)}
              />
              <span>{t('settings.attachEnabled')}</span>
            </label>

            <label className="nf-setting-toggle" style={{ marginTop: 8 }}>
              <input
                type="checkbox"
                checked={attach.attach_ball_enabled}
                onChange={(e) => updateAttach({ attach_ball_enabled: e.target.checked })}
              />
              <span>🐟 {t('settings.attachBallEnabled')}</span>
            </label>
            <span className="nf-setting-desc">{t('settings.attachBallDesc')}</span>
            <span className="nf-setting-desc">{t('settings.attachBallIndependent')}</span>

            {attach.attach_ball_enabled && (
              <div style={{ marginTop: 8 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 8 }}>
                  <span className="nf-setting-desc">{t('settings.attachBallSize')}</span>
                  <span style={{ fontSize: 12, fontVariantNumeric: 'tabular-nums' }}>
                    {attach.attach_ball_size} px
                  </span>
                </div>
                <input
                  type="range"
                  min={BALL_MIN_SIZE}
                  max={BALL_MAX_SIZE}
                  step={BALL_SIZE_STEP}
                  value={attach.attach_ball_size}
                  aria-label={t('settings.attachBallSize')}
                  aria-valuetext={`${attach.attach_ball_size} px`}
                  onChange={(e) => updateAttach({
                    attach_ball_size: clampBallSize(Number(e.target.value)),
                  })}
                  style={{
                    width: '100%', marginTop: 6, cursor: 'pointer',
                    accentColor: 'var(--nf-accent)',
                  }}
                />
                <span className="nf-setting-desc">{t('settings.attachBallSizeDesc')}</span>

                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 8, marginTop: 10 }}>
                  <span className="nf-setting-desc">{t('settings.attachBallIntensity')}</span>
                  <span style={{ fontSize: 12, fontVariantNumeric: 'tabular-nums' }}>
                    {attach.attach_ball_intensity.toFixed(1)}×
                  </span>
                </div>
                <input
                  type="range"
                  min={0.4}
                  max={1.6}
                  step={0.1}
                  value={attach.attach_ball_intensity}
                  aria-label={t('settings.attachBallIntensity')}
                  aria-valuetext={`${attach.attach_ball_intensity.toFixed(1)}×`}
                  onChange={(e) => updateAttach({
                    attach_ball_intensity: Number(e.target.value),
                  })}
                  style={{
                    width: '100%', marginTop: 6, cursor: 'pointer',
                    accentColor: 'var(--nf-accent)',
                  }}
                />
                <span className="nf-setting-desc">{t('settings.attachBallIntensityDesc')}</span>

                <label className="nf-setting-toggle" style={{ marginTop: 8 }}>
                  <input
                    type="checkbox"
                    checked={attach.attach_ball_glitch}
                    onChange={(e) => updateAttach({ attach_ball_glitch: e.target.checked })}
                  />
                  <span>⚡ {t('settings.attachBallGlitch')}</span>
                </label>
                <span className="nf-setting-desc">{t('settings.attachBallGlitchDesc')}</span>

                <span className="nf-setting-desc" style={{ display: 'block', marginTop: 10 }}>
                  {t('settings.attachBallRenderer')}
                </span>
                <div className="nf-seg" style={{ marginTop: 4 }}>
                  {(['auto', 'tk'] as const).map((mode) => (
                    <button
                      key={mode}
                      className={attach.attach_ball_renderer === mode ? 'active' : ''}
                      onClick={(e) => {
                        e.preventDefault();
                        updateAttach({ attach_ball_renderer: mode });
                      }}
                    >
                      {t(`settings.attachBallRenderer_${mode}`)}
                    </button>
                  ))}
                </div>
                <span className="nf-setting-desc">{t('settings.attachBallRendererDesc')}</span>

                <span className="nf-setting-desc" style={{ display: 'block', marginTop: 10 }}>
                  {t('settings.attachBallGlow')}
                  <span style={{ marginLeft: 6, color: 'var(--nf-accent)' }}>
                    {attach.attach_ball_glow.toFixed(1)}×
                  </span>
                </span>
                <input
                  type="range"
                  min={0}
                  max={2}
                  step={0.1}
                  value={attach.attach_ball_glow}
                  aria-label={t('settings.attachBallGlow')}
                  aria-valuetext={`${attach.attach_ball_glow.toFixed(1)}×`}
                  onChange={(e) => updateAttach({
                    attach_ball_glow: Number(e.target.value),
                  })}
                  style={{
                    width: '100%', marginTop: 6, cursor: 'pointer',
                    accentColor: 'var(--nf-accent)',
                  }}
                />
                <span className="nf-setting-desc">{t('settings.attachBallGlowDesc')}</span>

                {packs.length > 0 && (
                  <>
                    <span className="nf-setting-desc" style={{ display: 'block', marginTop: 10 }}>
                      {t('settings.attachBallPack')}
                    </span>
                    <div className="nf-seg" style={{ marginTop: 4 }}>
                      {packs.map((pack) => (
                        <button
                          key={pack.id}
                          className={attach.attach_ball_pack === pack.id ? 'active' : ''}
                          onClick={(e) => { e.preventDefault(); updateAttach({ attach_ball_pack: pack.id }); }}
                        >
                          {i18n.language.startsWith('en') ? pack.label_en : pack.label}
                        </button>
                      ))}
                    </div>
                    <span className="nf-setting-desc">{t('settings.attachBallPackDesc')}</span>
                  </>
                )}
              </div>
            )}

            {attach.attach_enabled && (
              <>
                <label className="nf-setting-label" style={{ marginTop: 10 }}>
                  <span className="nf-setting-desc">{t('settings.attachHotkey')}</span>
                  <input
                    type="text"
                    className="nf-setting-input"
                    value={attach.attach_hotkey}
                    onKeyDown={handleAttachHotkeyKeyDown}
                    onChange={() => { /* 按键采集，不做文本输入 */ }}
                    placeholder="f2"
                    readOnly
                    style={{ marginTop: 2, cursor: 'pointer', width: 160 }}
                  />
                  <span className="nf-setting-desc">{t('settings.attachHotkeyDesc')}</span>
                </label>

                <div style={{ marginTop: 8 }}>
                  <span className="nf-setting-desc">{t('settings.attachContext')}</span>
                  <div className="nf-seg" style={{ marginTop: 4 }}>
                    <button
                      className={attach.attach_context === 'selection' ? 'active' : ''}
                      onClick={(e) => { e.preventDefault(); updateAttach({ attach_context: 'selection' }); }}
                    >
                      {t('settings.attachContextSelection')}
                    </button>
                    <button
                      className={attach.attach_context === 'cursor' ? 'active' : ''}
                      onClick={(e) => { e.preventDefault(); updateAttach({ attach_context: 'cursor' }); }}
                    >
                      {t('settings.attachContextCursor')}
                    </button>
                    <button
                      className={attach.attach_context === 'document' ? 'active' : ''}
                      onClick={(e) => { e.preventDefault(); updateAttach({ attach_context: 'document' }); }}
                    >
                      {t('settings.attachContextDocument')}
                    </button>
                  </div>
                  <span className="nf-setting-desc">{t('settings.attachContextDesc')}</span>
                </div>

                <div style={{ marginTop: 8 }}>
                  <span className="nf-setting-desc">{t('settings.attachMode')}</span>
                  <div className="nf-seg" style={{ marginTop: 4 }}>
                    <button
                      className={attach.attach_mode === 'hint' ? 'active' : ''}
                      onClick={(e) => { e.preventDefault(); updateAttach({ attach_mode: 'hint' }); }}
                    >
                      {t('settings.attachModeHint')}
                    </button>
                    <button
                      className={attach.attach_mode === 'guide' ? 'active' : ''}
                      onClick={(e) => { e.preventDefault(); updateAttach({ attach_mode: 'guide' }); }}
                    >
                      {t('settings.attachModeGuide')}
                    </button>
                  </div>
                </div>

                <div style={{ display: 'flex', gap: 12, marginTop: 10 }}>
                  <label className="nf-setting-label" style={{ flex: 1 }}>
                    <span className="nf-setting-desc">{t('settings.attachWordCount')}：<strong>{attach.attach_word_count}</strong></span>
                    <input
                      type="range" min={20} max={500} step={10}
                      value={attach.attach_word_count}
                      onChange={(e) => updateAttach({ attach_word_count: Number(e.target.value) })}
                    />
                  </label>
                  <label className="nf-setting-label" style={{ flex: 1 }}>
                    <span className="nf-setting-desc">{t('settings.attachTemperature')}：<strong>{attach.attach_temperature}</strong></span>
                    <input
                      type="range" min={0} max={2} step={0.1}
                      value={attach.attach_temperature}
                      onChange={(e) => updateAttach({ attach_temperature: Number(e.target.value) })}
                    />
                  </label>
                </div>

                <label className="nf-setting-label" style={{ marginTop: 8 }}>
                  <span className="nf-setting-desc">{t('settings.attachTheme')}</span>
                  <select
                    className="nf-setting-input"
                    value={attach.attach_theme}
                    onChange={(e) => updateAttach({ attach_theme: e.target.value })}
                    style={{ marginTop: 2, width: 120 }}
                  >
                    <option value="dark">{t('settings.attachThemeDark')}</option>
                    <option value="light">{t('settings.attachThemeLight')}</option>
                  </select>
                </label>

                <label className="nf-setting-toggle" style={{ marginTop: 10 }}>
                  <input
                    type="checkbox"
                    checked={!!attach.attach_save_folder}
                    onChange={(e) =>
                      updateAttach({ attach_save_folder: e.target.checked ? local.folderPath || '' : '' })
                    }
                  />
                  <span>{t('settings.attachSave')}</span>
                </label>
                {attach.attach_save_folder !== '' && (
                  <>
                    <select
                      className="nf-setting-input"
                      value={attach.attach_save_folder}
                      onChange={(e) => updateAttach({ attach_save_folder: e.target.value })}
                      style={{ marginTop: 4 }}
                    >
                      {!attach.attach_save_folder && <option value="">{t('settings.attachSaveOff')}</option>}
                      {local.folderPath && (
                        <option value={local.folderPath}>
                          {local.folderPath.split(/[\\/]/).pop() || local.folderPath}
                        </option>
                      )}
                      {recentProjects
                        .filter((p) => p.folderPath !== local.folderPath)
                        .map((p) => (
                          <option key={p.folderPath} value={p.folderPath}>
                            {p.folderPath.split(/[\\/]/).pop() || p.folderPath}
                          </option>
                        ))}
                      {!local.folderPath &&
                        !recentProjects.some((p) => p.folderPath === attach.attach_save_folder) && (
                          <option value={attach.attach_save_folder}>{attach.attach_save_folder}</option>
                        )}
                    </select>
                    <span className="nf-setting-desc">{t('settings.attachSaveDesc')}</span>
                  </>
                )}

                <div className="nf-setting-subsection" style={{ marginTop: 10 }}>
                  <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 6, color: 'var(--nf-text-primary)' }}>
                    🗑 {t('settings.attachScrap')}
                  </div>
                  <label className="nf-setting-toggle">
                    <input
                      type="checkbox"
                      checked={attach.attach_scrap_enabled}
                      onChange={(e) => updateAttach({ attach_scrap_enabled: e.target.checked })}
                    />
                    <span>{t('settings.attachScrapEnabled')}</span>
                  </label>
                  <span className="nf-setting-desc">{t('settings.attachScrapDesc')}</span>
                  {attach.attach_scrap_enabled && (
                    <label className="nf-setting-label" style={{ marginTop: 6 }}>
                      <span className="nf-setting-desc">{t('settings.attachScrapCapacity')}</span>
                      <input
                        type="number"
                        className="nf-setting-input"
                        value={attach.attach_scrap_capacity}
                        onChange={(e) =>
                          updateAttach({
                            attach_scrap_capacity: Math.max(1, Math.min(1000, Number(e.target.value) || 100)),
                          })
                        }
                        min={1} max={1000} step={10}
                        style={{ marginTop: 2, width: 90 }}
                      />
                    </label>
                  )}
                </div>

                <label className="nf-setting-label" style={{ marginTop: 8 }}>
                  <span className="nf-setting-desc">{t('settings.attachCopyDelay')}</span>
                  <input
                    type="number"
                    className="nf-setting-input"
                    value={attach.attach_copy_delay}
                    onChange={(e) =>
                      updateAttach({
                        attach_copy_delay: Math.max(0.05, Math.min(2, Number(e.target.value) || 0.25)),
                      })
                    }
                    min={0.05} max={2} step={0.05}
                    style={{ marginTop: 2, width: 90 }}
                  />
                  <span className="nf-setting-desc">{t('settings.attachCopyDelayDesc')}</span>
                </label>

                <label className="nf-setting-label" style={{ marginTop: 8 }}>
                  {t('settings.attachContextChars')}：<strong>
                    {attach.attach_context_chars === 0
                      ? t('settings.attachContextAll')
                      : attach.attach_context_chars.toLocaleString()}
                  </strong>
                  <input type="range" min={0} max={20000} step={500}
                    value={attach.attach_context_chars}
                    onChange={(e) => updateAttach({ attach_context_chars: Number(e.target.value) })} />
                  <span className="nf-setting-desc">{t('settings.attachContextCharsDesc')}</span>
                </label>

                <div className="nf-setting-test-row">
                  <button className="nf-btn nf-btn-primary" onClick={handleAttachTest}>
                    🪝 {t('settings.attachTest')}
                  </button>
                </div>
              </>
            )}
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
                <div className="nf-seg">
                  <button
                    className={local.memoryContextMode === 'end' ? 'active' : ''}
                    onClick={(e) => { e.preventDefault(); update({ memoryContextMode: 'end' }); }}
                  >
                    📄 {t('quickParams.memoryContextEnd')}
                  </button>
                  <button
                    className={local.memoryContextMode === 'cursor' ? 'active' : ''}
                    onClick={(e) => { e.preventDefault(); update({ memoryContextMode: 'cursor' }); }}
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
              {/* Backup history: newest first, restore requires confirmation. */}
              <div className="nf-backup-head">
                <span className="nf-backup-list-title">{t('settings.backupListTitle')}</span>
                <button
                  type="button"
                  className="nf-btn nf-btn-cancel nf-backup-refresh"
                  onClick={() => void loadBackups()}
                  disabled={!settings.folderPath || backupsLoading || restoringName !== null}
                  title={t('settings.backupRefreshTitle')}
                >
                  {backupsLoading
                    ? `⏳ ${t('settings.backupRefreshing')}`
                    : `🔄 ${t('settings.backupRefresh')}`}
                </button>
              </div>
              {!settings.folderPath ? (
                <span className="nf-backup-empty">{t('settings.backupNoFolder')}</span>
              ) : backupsLoading && backups.length === 0 ? (
                <span className="nf-backup-empty" role="status">{t('settings.backupLoading')}</span>
              ) : backupsError ? (
                <span className="nf-backup-error" role="alert">
                  ⚠️ {t('settings.backupLoadFailed', { error: backupsError })}
                </span>
              ) : backups.length === 0 ? (
                <span className="nf-backup-empty">{t('settings.backupEmpty')}</span>
              ) : (
                <ul className="nf-backup-list" aria-label={t('settings.backupListTitle')}>
                  {backups.map((backup) => (
                    <li key={backup.name} className="nf-backup-item">
                      <span className="nf-backup-time" title={backup.created}>
                        {formatBackupTime(backup.created)}
                      </span>
                      <span className="nf-backup-size">{formatBackupSize(backup.size_bytes)}</span>
                      <span className="nf-backup-name" title={backup.name}>{backup.name}</span>
                      <button
                        type="button"
                        className="nf-btn nf-btn-cancel nf-backup-restore"
                        disabled={restoringName !== null || creatingBackup}
                        title={t('settings.backupRestoreItemTitle', { name: backup.name })}
                        onClick={() => setRestoreTarget(backup)}
                      >
                        {restoringName === backup.name
                          ? `⏳ ${t('settings.backupRestoring')}`
                          : t('settings.backupRestore')}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              <div className="nf-backup-actions">
                <button
                  type="button"
                  className="nf-btn nf-btn-primary"
                  onClick={() => void handleCreateBackup()}
                  disabled={!settings.folderPath || creatingBackup || restoringName !== null}
                  title={settings.folderPath ? t('settings.backupNow') : t('settings.backupNeedFolder')}
                >
                  {creatingBackup ? `⏳ ${t('settings.backupCreating')}` : t('settings.backupNow')}
                </button>
              </div>
            </div>
          </div>
        </div>

        <div className="nf-settings-footer">
          <button className="nf-btn nf-btn-cancel" onClick={handleReset}>{t('settings.reset')}</button>
          <button className="nf-btn nf-btn-confirm" onClick={handleSave}>{t('settings.save')}</button>
        </div>
      </div>

      {attachConfirmOpen && (
        <div className="nf-modal-overlay" onClick={() => setAttachConfirmOpen(false)}>
          <div className="nf-modal" style={{ maxWidth: 440 }} onClick={(e) => e.stopPropagation()}>
            <div className="nf-modal-header">
              <span className="nf-modal-icon">🪝</span>
              <span className="nf-modal-title">{t('settings.attachEnableTitle')}</span>
            </div>
            <div className="nf-setting-warning" style={{ marginTop: 0 }}>
              ⚠️ {t('settings.attachWarning')}
            </div>
            <span className="nf-setting-desc" style={{ display: 'block', marginTop: 10 }}>
              {t('settings.attachEnableBody')}
            </span>
            <div className="nf-btn-row" style={{ marginTop: 14 }}>
              <button className="nf-btn nf-btn-cancel" onClick={() => setAttachConfirmOpen(false)}>
                {t('confirmModal.cancel')}
              </button>
              <button
                className="nf-btn nf-btn-confirm"
                onClick={() => { updateAttach({ attach_enabled: true }); setAttachConfirmOpen(false); }}
              >
                ✅ {t('settings.attachEnableConfirm')}
              </button>
            </div>
          </div>
        </div>
      )}

      {restoreTarget && (
        <div
          className="nf-modal-overlay"
          onClick={(e) => {
            // 别让点击遮罩冒泡到设置面板的 onClose，把整个面板一起关掉。
            e.stopPropagation();
            if (restoringName === null) setRestoreTarget(null);
          }}
        >
          <div
            className="nf-modal"
            style={{ maxWidth: 440 }}
            role="dialog"
            aria-modal="true"
            aria-label={t('settings.backupRestoreTitle')}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="nf-modal-header">
              <span className="nf-modal-icon">♻️</span>
              <span className="nf-modal-title">{t('settings.backupRestoreTitle')}</span>
            </div>
            <div className="nf-setting-warning" style={{ marginTop: 0 }}>
              ⚠️ {t('settings.backupRestoreWarning')}
            </div>
            <span className="nf-setting-desc" style={{ display: 'block', marginTop: 10, lineHeight: 1.6 }}>
              {t('settings.backupRestoreTarget', { name: restoreTarget.name })}
            </span>
            <span className="nf-setting-desc" style={{ display: 'block', marginTop: 6, lineHeight: 1.6 }}>
              ♻️ {t('settings.backupRestoreSafetyNote')}
            </span>
            <div className="nf-btn-row" style={{ marginTop: 14 }}>
              <button
                type="button"
                className="nf-btn nf-btn-cancel"
                onClick={() => setRestoreTarget(null)}
                disabled={restoringName !== null}
              >
                {t('confirmModal.cancel')}
              </button>
              <button
                type="button"
                className="nf-btn nf-btn-confirm"
                onClick={() => void handleRestoreConfirm()}
                disabled={restoringName !== null}
              >
                {restoringName !== null
                  ? `⏳ ${t('settings.backupRestoring')}`
                  : `♻️ ${t('settings.backupRestoreConfirm')}`}
              </button>
            </div>
          </div>
        </div>
      )}

      <NoRegretModal
        open={noRegretConfirmOpen}
        onConfirm={handleNoRegretConfirmClose}
        onCancel={() => setNoRegretConfirmOpen(false)}
      />
    </div>
  );
}
