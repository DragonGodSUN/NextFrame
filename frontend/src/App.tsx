import { useState, useCallback, useEffect, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { useApp, useDispatch } from './context/AppContext';
import { useSessionStats } from './hooks/useSessionStats';
import { useEditor } from './hooks/useEditor';
import { useFileManager } from './hooks/useFileManager';
import { useHintGeneration, type EditorMode } from './hooks/useHintGeneration';
import { useFloatWindow } from './hooks/useFloatWindow';
import { useAutoPersist } from './hooks/useAutoPersist';
import { useShortcuts } from './hooks/useShortcuts';
import { useNoRegret } from './hooks/useNoRegret';
import { loadProjectConfig, touchProject, getRecentProjects, saveProjectConfig } from './api/projectStore';
import { ConfirmModal } from './components/ConfirmModal';
import { ContextLimitModal } from './components/ContextLimitModal';
import { NoRegretModal } from './components/NoRegretModal';
import { SettingsPanel } from './components/SettingsPanel';
import { WritingSetupPanel } from './components/WritingSetupPanel';
import { StatusBar } from './components/StatusBar';
import { FileSidebar, type FileSidebarHandle } from './components/FileSidebar';
import { DraftMonitor } from './components/DraftMonitor';
import { HintCard } from './components/HintCard';
import { GuideCard } from './components/GuideCard';
import { HintDock } from './components/HintDock';
import { HistoryPanel } from './components/HistoryPanel';
import { EventTreePanel } from './components/EventTreePanel';
import { ProjectScreen } from './components/ProjectScreen';
import { QuickParams } from './components/QuickParams';
import { Toast } from './components/Toast';
import { AppToolbar } from './components/AppToolbar';
import { EditorTools } from './components/EditorTools';
import { FocusBar } from './components/FocusBar';
import './App.css';

function App() {
  const { settings, focusMode } = useApp();
  const { t } = useTranslation();
  const dispatch = useDispatch();

  const [settingsOpen, setSettingsOpen] = useState(false);
  // 「完整设置 →」从挂载快捷面板跳进来时定位到挂载区；普通 ⚙️ 入口为 null（停在顶部）。
  const [settingsFocus, setSettingsFocus] = useState<'attach' | null>(null);
  const [setupOpen, setSetupOpen] = useState(false);
  const [monitorOpen, setMonitorOpen] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [eventTreeOpen, setEventTreeOpen] = useState(false);
  const [paramsOpen, setParamsOpen] = useState(false);
  const [mode, setMode] = useState<EditorMode>('hint');
  // 关闭「落子无悔」需点确认弹窗（开启无需确认）。
  const [noRegretConfirmOpen, setNoRegretConfirmOpen] = useState(false);

  const editor = useEditor(settings.folderPath);
  const { elapsedStr } = useSessionStats();

  const fileSidebarRef = useRef<FileSidebarHandle>(null);
  const reloadFiles = useCallback(() => { fileSidebarRef.current?.reloadFiles(); }, []);

  const { handleFileSelect, handleNewFile, saveFile } = useFileManager(editor, reloadFiles);

  const handleFileRenamed = useCallback((oldPath: string, file: NonNullable<typeof editor.currentFile>) => {
    if (editor.currentFile?.path === oldPath) {
      editor.setCurrentFile(file);
    }
  }, [editor]);

  useAutoPersist(editor);

  const hint = useHintGeneration(editor, saveFile, mode);
  // Float state hoisted here (single source of truth): the cards receive it
  // as a prop and the dock shell hides itself while the card is floating.
  const float = useFloatWindow();

  // ── Save handler for Ctrl+S (saveFile + toast + reload) ──
  const onSave = useCallback(async () => {
    if (!editor.currentFile || !editor.dirty) return;
    const ok = await saveFile(editor.currentFile.path, editor.editorText);
    if (ok) {
      dispatch({ type: 'SET_TOAST', payload: `💾 已保存：${editor.currentFile.name}` });
      setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 1500);
    }
  }, [editor, saveFile, dispatch]);

  // ── 「落子无悔」toggle: enabling is instant; disabling requires clicking
  //    through the confirmation modal (friction is the point) ──
  const handleNoRegretToggle = useCallback(() => {
    if (settings.noRegretMode) {
      setNoRegretConfirmOpen(true);
      return;
    }
    dispatch({ type: 'SETTINGS_UPDATE', payload: { noRegretMode: true } });
    if (settings.folderPath) saveProjectConfig(settings.folderPath, { noRegretMode: true });
    dispatch({ type: 'SET_TOAST', payload: { key: 'editor.noRegretEnabled' } });
    setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 2000);
  }, [settings.noRegretMode, settings.folderPath, dispatch]);

  const handleNoRegretConfirmClose = useCallback(() => {
    setNoRegretConfirmOpen(false);
    dispatch({ type: 'SETTINGS_UPDATE', payload: { noRegretMode: false } });
    if (settings.folderPath) saveProjectConfig(settings.folderPath, { noRegretMode: false });
    dispatch({ type: 'SET_TOAST', payload: { key: 'editor.noRegretDisabled' } });
    setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 2000);
  }, [settings.folderPath, dispatch]);

  const noRegret = useNoRegret(
    settings.noRegretMode,
    settings.noRegretQuota,
    editor.editorText,
    editor.handleEditorChange,
    editor.editorRef,
  );

  // ── Shortcuts ──
  useShortcuts({
    onTrigger: hint.trigger,
    onSave,
    reloadFiles,
    setHistoryOpen,
    dismissHint: hint.dismissHint,
    hintVisible: !!(hint.hintText || hint.hintReasoning),
  });

  // ── Load per-project config when folderPath changes ──
  useEffect(() => {
    if (!settings.folderPath) return;
    const cfg = loadProjectConfig(settings.folderPath);
    touchProject(settings.folderPath);
    if (
      cfg.draftWordCount !== settings.draftWordCount ||
      cfg.hintWordCount !== settings.hintWordCount ||
      cfg.temperature !== settings.temperature ||
      cfg.showConfirm !== settings.showConfirm ||
      cfg.backupIntervalMin !== settings.backupIntervalMin ||
      cfg.backupCount !== settings.backupCount ||
      cfg.memoryContextMode !== settings.memoryContextMode ||
      cfg.memoryStartChapter !== settings.memoryStartChapter ||
      cfg.hintContextLimit !== settings.hintContextLimit ||
      cfg.noRegretMode !== settings.noRegretMode ||
      cfg.noRegretQuota !== settings.noRegretQuota ||
      cfg.setupPrefixHint !== settings.setupPrefixHint ||
      cfg.setupPrefixMemory !== settings.setupPrefixMemory ||
      cfg.setupPrefixDraft !== settings.setupPrefixDraft
    ) {
      dispatch({
        type: 'SETTINGS_UPDATE',
        payload: {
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
        },
      });
    }
  }, [settings.folderPath]); // eslint-disable-line react-hooks/exhaustive-deps

  // ── Auto-load most recent project on first mount ──
  useEffect(() => {
    if (settings.folderPath) return;
    const recent = getRecentProjects();
    if (recent.length > 0 && recent[0].folderPath) {
      dispatch({ type: 'SETTINGS_UPDATE', payload: { folderPath: recent[0].folderPath } });
      return;
    }
    fetch(`${settings.backendUrl}/api/projects/list`)
      .then(r => r.json())
      .then(d => {
        if (d.projects?.length > 0) {
          dispatch({ type: 'SETTINGS_UPDATE', payload: { folderPath: d.projects[0].path } });
        }
      })
      .catch(() => {});
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const increaseFont = () => editor.setFontSize((s) => Math.min(s + 2, 28));
  const decreaseFont = () => editor.setFontSize((s) => Math.max(s - 2, 10));

  return (
    <div className="nf-app">
      {/* Toolbar */}
      {!focusMode && (
        <AppToolbar
          mode={mode}
          setMode={setMode}
          currentFile={editor.currentFile}
          dirty={editor.dirty}
          charCount={editor.charCount}
          elapsedStr={elapsedStr}
          onHistoryOpen={() => setHistoryOpen(true)}
          onEventTreeOpen={() => setEventTreeOpen(true)}
          onParamsToggle={() => setParamsOpen((v) => !v)}
        />
      )}

      {focusMode && (
        <FocusBar currentFile={editor.currentFile} charCount={editor.charCount} />
      )}

      {/* Main area: sidebar + editor */}
      <div className="nf-main">
        {!settings.folderPath ? (
          <ProjectScreen onProjectOpen={() => {}} />
        ) : (
          <div className="nf-workspace">
            {!focusMode && (
              <FileSidebar
                ref={fileSidebarRef}
                currentFilePath={editor.currentFile?.path ?? null}
                onFileSelect={handleFileSelect}
                onNewFile={handleNewFile}
                onFileRenamed={handleFileRenamed}
              />
            )}
            <div className="nf-editor">
              <EditorTools
                focusMode={focusMode}
                noRegretMode={settings.noRegretMode}
                fontSize={editor.fontSize}
                currentFile={editor.currentFile}
                onDecreaseFont={decreaseFont}
                onIncreaseFont={increaseFont}
                onSave={() => saveFile(editor.currentFile!.path, editor.editorText).then((ok) => {
                  if (ok) reloadFiles();
                })}
                onNoRegretToggle={handleNoRegretToggle}
              />
              <textarea
                ref={editor.editorRef}
                className="nf-editor-textarea"
                style={{ fontSize: `${editor.fontSize}px` }}
                value={editor.editorText}
                {...noRegret}
                placeholder={editor.currentFile ? t('hintCard.empty') : t('hintCard.empty')}
                spellCheck={false}
                autoFocus
              />
            </div>
            {/* Hint / guidance dock — a right-hand column; both cards share
                the hook's hint state. Sits OUTSIDE .nf-editor so a streaming
                prediction never squeezes the textarea's height. The float
                state is hoisted here: while the card floats, the dock shell
                unmounts and the editor regains the full width. */}
            {(hint.hintText || hint.hintReasoning || hint.hintLoading) && (
              float.floating ? (
                mode === 'guide' ? (
                  <GuideCard
                    text={hint.hintText}
                    reasoning={hint.hintReasoning}
                    loading={hint.hintLoading}
                    onDismiss={hint.dismissHint}
                    usage={hint.hintUsage ?? undefined}
                    float={float}
                  />
                ) : (
                  <HintCard
                    text={hint.hintText}
                    reasoning={hint.hintReasoning}
                    loading={hint.hintLoading}
                    onDismiss={hint.dismissHint}
                    usage={hint.hintUsage ?? undefined}
                    float={float}
                  />
                )
              ) : (
                <HintDock>
                  {mode === 'guide' ? (
                    <GuideCard
                      text={hint.hintText}
                      reasoning={hint.hintReasoning}
                      loading={hint.hintLoading}
                      onDismiss={hint.dismissHint}
                      usage={hint.hintUsage ?? undefined}
                      float={float}
                    />
                  ) : (
                    <HintCard
                      text={hint.hintText}
                      reasoning={hint.hintReasoning}
                      loading={hint.hintLoading}
                      onDismiss={hint.dismissHint}
                      usage={hint.hintUsage ?? undefined}
                      float={float}
                    />
                  )}
                </HintDock>
              )
            )}
          </div>
        )}
      </div>

      {!focusMode && (
        <StatusBar
          onSettingsOpen={(section) => {
            setSettingsFocus(section ?? null);
            setSettingsOpen(true);
          }}
          onSetupOpen={() => setSetupOpen(true)}
          onMonitorOpen={() => setMonitorOpen(true)}
        />
      )}

      <ConfirmModal />
      <ContextLimitModal
        warning={hint.contextWarning}
        onResolve={hint.resolveContextWarning}
      />
      <NoRegretModal
        open={noRegretConfirmOpen}
        onConfirm={handleNoRegretConfirmClose}
        onCancel={() => setNoRegretConfirmOpen(false)}
      />
      <SettingsPanel
        open={settingsOpen}
        focusSection={settingsFocus}
        onClose={() => { setSettingsOpen(false); setSettingsFocus(null); }}
      />
      <WritingSetupPanel open={setupOpen} onClose={() => setSetupOpen(false)} />
      <QuickParams open={paramsOpen} onClose={() => setParamsOpen(false)} mode={mode} />
      <HistoryPanel open={historyOpen} onClose={() => setHistoryOpen(false)} />
        <EventTreePanel
          open={eventTreeOpen}
          onClose={() => setEventTreeOpen(false)}
          onOpenFile={(file) => {
            setEventTreeOpen(false);
            void handleFileSelect(file);
          }}
        />
      <DraftMonitor open={monitorOpen} onClose={() => setMonitorOpen(false)} />
      <Toast />
    </div>
  );
}

export default App;
