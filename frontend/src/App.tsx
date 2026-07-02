import { useState, useCallback, useEffect, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import type { FileInfo } from '@nextframe/shared';
import { useApp, useDispatch } from './context/AppContext';
import { getClient } from './api/client';
import { useAutoSave } from './hooks/useAutoSave';
import { useSessionStats } from './hooks/useSessionStats';
import { loadProjectConfig, touchProject, getRecentProjects } from './api/projectStore';
import { saveHintRemote } from './api/hintStore';
import { streamFromBackend } from './api/stream';
import { ConfirmModal } from './components/ConfirmModal';
import { SettingsPanel } from './components/SettingsPanel';
import { StatusBar } from './components/StatusBar';
import { FileSidebar } from './components/FileSidebar';
import { DraftMonitor } from './components/DraftMonitor';
import { HintCard } from './components/HintCard';
import { HistoryPanel } from './components/HistoryPanel';
import { ProjectScreen } from './components/ProjectScreen';
import { QuickParams } from './components/QuickParams';
import { Toast } from './components/Toast';
import './App.css';

function App() {
  const { settings, generating, focusMode } = useApp();
  const { t, i18n } = useTranslation();
  const dispatch = useDispatch();
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [monitorOpen, setMonitorOpen] = useState(false);
  const [editorText, setEditorText] = useAutoSave();
  const editorRef = useRef<HTMLTextAreaElement>(null);
  const { elapsedStr } = useSessionStats();
  const [fontSize, setFontSize] = useState(16);

  // ── Mode ──
  type EditorMode = 'draft' | 'hint' | 'memory';
  const [mode, setMode] = useState<EditorMode>('hint');

  // ── Hint state ──
  const [hintText, setHintText] = useState('');
  const [hintReasoning, setHintReasoning] = useState('');
  const [hintLoading, setHintLoading] = useState(false);
  const [cacheHitTokens, setCacheHitTokens] = useState(0);
  const [cacheMissTokens, setCacheMissTokens] = useState(0);

  // ── History panel ──
  const [historyOpen, setHistoryOpen] = useState(false);

  // ── Quick params panel ──
  const [paramsOpen, setParamsOpen] = useState(false);

  // ── File state ──
  const [currentFile, setCurrentFile] = useState<FileInfo | null>(null);
  const [dirty, setDirty] = useState(false);

  // ── Project config loading ──
  // When folderPath changes, load that project's saved config
  useEffect(() => {
    if (!settings.folderPath) return;
    const cfg = loadProjectConfig(settings.folderPath);
    touchProject(settings.folderPath);
    // Only update if different from current
    if (
      cfg.draftWordCount !== settings.draftWordCount ||
      cfg.hintWordCount !== settings.hintWordCount ||
      cfg.temperature !== settings.temperature ||
      cfg.showConfirm !== settings.showConfirm
    ) {
      dispatch({
        type: 'SETTINGS_UPDATE',
        payload: {
          draftWordCount: cfg.draftWordCount,
          hintWordCount: cfg.hintWordCount,
          temperature: cfg.temperature,
          showConfirm: cfg.showConfirm,
        },
      });
    }
  }, [settings.folderPath]); // eslint-disable-line react-hooks/exhaustive-deps

  // Auto-load most recent project on first mount (if no folder set)
  useEffect(() => {
    if (settings.folderPath) return;
    const recent = getRecentProjects();
    if (recent.length > 0 && recent[0].folderPath) {
      dispatch({
        type: 'SETTINGS_UPDATE',
        payload: { folderPath: recent[0].folderPath },
      });
      return;
    }
    // Fallback: check default projects/ for any project folder
    fetch(`${settings.backendUrl}/api/projects/list`)
      .then(r => r.json())
      .then(d => {
        if (d.projects?.length > 0) {
          dispatch({
            type: 'SETTINGS_UPDATE',
            payload: { folderPath: d.projects[0].path },
          });
        }
      })
      .catch(() => {});
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Load file list when folder changes
  useEffect(() => {
    setCurrentFile(null);
    setEditorText('');
    setDirty(false);
  }, [settings.folderPath]);

  // ── File operations ──

  const handleFileSelect = useCallback(async (file: FileInfo) => {
    // Save current file if dirty
    if (dirty && currentFile) {
      await saveFile(currentFile.path, editorText);
    }
    try {
      const client = getClient(settings.backendUrl);
      const resp = await client.readFile(file.path);
      setEditorText(resp.content);
      setCurrentFile(file);
      setDirty(false);
    } catch (err: any) {
      dispatch({ type: 'SET_TOAST', payload: '❌ ' + t('hintCard.error') + ': ' + (err?.message || '') });
      setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
    }
  }, [dirty, currentFile, editorText, settings.backendUrl, dispatch, setEditorText]);

  const handleNewFile = useCallback(async () => {
    if (!settings.folderPath) return;
    // Save current first
    if (dirty && currentFile) {
      await saveFile(currentFile.path, editorText);
    }
    try {
      const client = getClient(settings.backendUrl);
      const resp = await client.createFile(settings.folderPath, '新章节');
      // Reload the file list
      (window as any).__nf_reload_files?.();
      // Switch to the new file
      setCurrentFile({
        name: resp.name,
        stem: resp.stem,
        path: resp.path,
        index: 0,
        char_count: 0,
        size_bytes: 0,
        modified: resp.modified,
      });
      setEditorText('');
      setDirty(false);
      dispatch({ type: 'SET_TOAST', payload: `✅ 已创建：${resp.name}` });
      setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 2000);
    } catch (err: any) {
      dispatch({ type: 'SET_TOAST', payload: '❌ ' + t('hintCard.error') + ': ' + (err?.message || '') });
      setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
    }
  }, [settings.folderPath, dirty, currentFile, editorText, settings.backendUrl, dispatch, setEditorText]);

  const saveFile = async (filePath: string, content: string) => {
    try {
      const client = getClient(settings.backendUrl);
      await client.saveFile(filePath, content);
      setDirty(false);
      return true;
    } catch (err: any) {
      dispatch({ type: 'SET_TOAST', payload: t('hintCard.error') + '：' + (err?.message ?? '') });
      setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
      return false;
    }
  };

  // ── Ctrl+S / Ctrl+H ──
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 's') {
        e.preventDefault();
        if (currentFile && dirty) {
          saveFile(currentFile.path, editorText).then((ok) => {
            if (ok) {
              (window as any).__nf_reload_files?.();
              dispatch({ type: 'SET_TOAST', payload: `💾 已保存：${currentFile.name}` });
              setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 1500);
            }
          });
        }
      }
      if ((e.ctrlKey || e.metaKey) && e.key === 'h') {
        e.preventDefault();
        setHistoryOpen((v) => !v);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [currentFile, dirty, editorText, settings.backendUrl, dispatch]);

  // ── Auto-save (periodic file save) ──
  useEffect(() => {
    if (!settings.autoSaveIntervalMin || settings.autoSaveIntervalMin <= 0) return;
    const ms = settings.autoSaveIntervalMin * 60_000;
    const timer = setInterval(() => {
      if (currentFile && dirty) {
        saveFile(currentFile.path, editorText).then((ok) => {
          if (ok) setDirty(false);
        });
      }
    }, ms);
    return () => clearInterval(timer);
  }, [settings.autoSaveIntervalMin, currentFile, dirty, editorText]);

  // ── Auto-backup (periodic zip) ──
  useEffect(() => {
    if (!settings.backupIntervalMin || settings.backupIntervalMin <= 0 || !settings.folderPath) return;
    const ms = settings.backupIntervalMin * 60_000;
    const doBackup = () => {
      fetch(`${settings.backendUrl}/api/backup/create`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ folder_path: settings.folderPath, keep_count: settings.backupCount }),
      }).catch(() => {});
    };
    const timer = setInterval(doBackup, ms);
    return () => clearInterval(timer);
  }, [settings.backupIntervalMin, settings.folderPath, settings.backupCount, settings.backendUrl]);

  // ── Track dirty ──
  const handleEditorChange = useCallback((value: string) => {
    setEditorText(value);
    if (currentFile && !dirty) setDirty(true);
  }, [currentFile, dirty, setEditorText]);

  // ── F2 handler ──
  const lastF2 = useRef(0);
  const handleF2 = useCallback(async () => {
    if (generating || hintLoading) return;
    // Debounce: 200ms cooldown
    if (Date.now() - lastF2.current < 200) return;
    lastF2.current = Date.now();

    // ── Hint mode: lightweight, no folder needed ──
    if (mode === 'hint') {
      const ta = editorRef.current;
      const start = ta?.selectionStart ?? 0;
      const end = ta?.selectionEnd ?? editorText.length;
      const hasSelection = start !== end;

      // 单句模式: 有选中 → 仅用选中文本作为上下文
      // 全文模式: 无选中 → 用光标之前的文本
      const context = hasSelection
        ? editorText.slice(start, end).trim()
        : editorText.slice(0, end).trim() || ' ';

      setHintLoading(true);
      setHintText('');
      setHintReasoning('');

      // Empty content guard — show hint without API call
      if (context.trim().length < 2) {
        setHintText(t('hintCard.empty'));
        setHintLoading(false);
        return;
      }

      if (settings.hintStreaming) {
        // ── Streaming hint ──
        streamFromBackend(
          `${settings.backendUrl}/api/hint/stream`,
          { context, temperature: settings.temperature, hint_word_count: settings.hintWordCount, lang: i18n.language },
          {
            onToken: (_delta, accumulated) => {
              setHintText(accumulated);
              setHintLoading(false);
            },
            onReasoning: (_delta, accumulated) => {
              setHintReasoning(accumulated);
              setHintLoading(false);
            },
            onDone: (fullText, reasoningText, cacheHit, cacheMiss) => {
              setHintLoading(false);
              setCacheHitTokens(cacheHit ?? 0);
              setCacheMissTokens(cacheMiss ?? 0);
              if (fullText) {
                if (settings.folderPath) {
                  saveHintRemote(settings.backendUrl, settings.folderPath,
                    context.slice(-200), fullText, 'hint', settings.temperature, reasoningText || '');
                }
              } else if (!reasoningText) {
                setHintText('（' + t('hintCard.noContent') + '）');
              }
            },
            onError: (msg) => {
              setHintLoading(false);
              setHintText('（' + t('hintCard.error') + '：' + msg.slice(0, 30) + '）');
            },
          },
        );
        return;
      }
      try {
        const client = getClient(settings.backendUrl);
        const resp = await client.hint(context, settings.temperature, settings.hintWordCount, i18n.language);
        const text = resp.hint_text?.trim();
        const reasoning = resp.reasoning_text?.trim() || '';
        setCacheHitTokens(resp.cache_hit_tokens ?? 0);
        setCacheMissTokens(resp.cache_miss_tokens ?? 0);
        if (text) {
          setHintText(text);
          setHintReasoning(reasoning);
          setHintLoading(false);
          if (settings.folderPath) {
            saveHintRemote(settings.backendUrl, settings.folderPath,
              context.slice(-200), text, 'hint', settings.temperature, reasoning);
          }
        } else if (reasoning) {
          setHintReasoning(reasoning);
          setHintLoading(false);
        } else {
          setHintLoading(false);
          setHintText('（' + t('hintCard.noContent') + '）');
          setHintReasoning('');
        }
      } catch (err: any) {
        setHintLoading(false);
        dispatch({ type: 'SET_TOAST', payload: { key: 'hintCard.error' } });
        setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
      }
      return;
    }

    // ── Memory-bank mode: preceding chapters + current file, small output ──
    if (mode === 'memory') {
      if (!settings.folderPath) {
        dispatch({ type: 'SET_TOAST', payload: { key: 'toast.noFolder' } });
        setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
        return;
      }
      if (!currentFile) {
        dispatch({ type: 'SET_TOAST', payload: { key: 'toast.noFile' } });
        setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
        return;
      }

      // Save before building context
      if (dirty && currentFile) {
        await saveFile(currentFile.path, editorText);
      }

      setHintLoading(true);
      setHintText('');
      setHintReasoning('');

      const ta = editorRef.current;
      const cursorPos = settings.memoryContextMode === 'cursor' ? (ta?.selectionEnd ?? editorText.length) : null;

      if (settings.hintStreaming) {
        streamFromBackend(
          `${settings.backendUrl}/api/hint/memory/stream`,
          {
            folder_path: settings.folderPath,
            current_file_path: currentFile.path,
            cursor_char_position: cursorPos,
            start_chapter: settings.memoryStartChapter,
            temperature: settings.temperature,
            hint_word_count: settings.hintWordCount,
            lang: i18n.language,
          },
          {
            onToken: (_delta, accumulated) => {
              setHintText(accumulated);
              setHintLoading(false);
            },
            onReasoning: (_delta, accumulated) => {
              setHintReasoning(accumulated);
              setHintLoading(false);
            },
            onDone: (fullText, reasoningText, cacheHit, cacheMiss) => {
              setHintLoading(false);
              setCacheHitTokens(cacheHit ?? 0);
              setCacheMissTokens(cacheMiss ?? 0);
              if (fullText && settings.folderPath) {
                saveHintRemote(settings.backendUrl, settings.folderPath,
                  currentFile.name, fullText, 'memory', settings.temperature, reasoningText || '');
              } else if (!reasoningText) {
                setHintText('（' + t('hintCard.noContent') + '）');
              }
            },
            onError: (msg) => {
              setHintLoading(false);
              setHintText('（' + t('hintCard.error') + '：' + msg.slice(0, 30) + '）');
            },
          },
        );
        return;
      }
      try {
        const client = getClient(settings.backendUrl);
        const resp = await client.memoryHint(
          settings.folderPath,
          currentFile.path,
          cursorPos,
          settings.memoryStartChapter,
          settings.temperature,
          settings.hintWordCount,
          i18n.language,
        );
        const text = resp.hint_text?.trim();
        const reasoning = resp.reasoning_text?.trim() || '';
        setCacheHitTokens(resp.cache_hit_tokens ?? 0);
        setCacheMissTokens(resp.cache_miss_tokens ?? 0);
        if (text) {
          setHintText(text);
          setHintReasoning(reasoning);
          setHintLoading(false);
          if (settings.folderPath) {
            saveHintRemote(settings.backendUrl, settings.folderPath,
              currentFile.name, text, 'memory', settings.temperature, reasoning);
          }
        } else if (reasoning) {
          setHintReasoning(reasoning);
          setHintLoading(false);
        } else {
          setHintLoading(false);
          setHintText('（' + t('hintCard.noContent') + '）');
          setHintReasoning('');
        }
      } catch (err: any) {
        setHintLoading(false);
        dispatch({ type: 'SET_TOAST', payload: { key: 'hintCard.error' } });
        setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
      }
      return;
    }

    // ── Draft mode: folder-based, full context ──
    if (!settings.folderPath) {
        dispatch({ type: 'SET_TOAST', payload: { key: 'toast.noFolder' } });
      setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
      return;
    }

    // Save before generating
    if (dirty && currentFile) {
      await saveFile(currentFile.path, editorText);
    }

    try {
      dispatch({ type: 'SET_TOAST', payload: { key: 'toast.scanning' } });
      const client = getClient(settings.backendUrl);
      const scanResult = await client.scan(settings.folderPath);
      dispatch({ type: 'SCAN_RESULT', payload: scanResult });
      dispatch({ type: 'SET_TOAST', payload: null });

      // Warn about invalid files
      if (scanResult.has_invalid_files && scanResult.invalid_files.length > 0) {
        const names = scanResult.invalid_files.slice(0, 3).join(', ');
        const more = scanResult.invalid_files.length > 3
          ? ` +${scanResult.invalid_files.length - 3}`
          : '';
        dispatch({
          type: 'SET_TOAST',
          payload: `⚠️ ${t('toast.invalidChapterFiles')}: ${names}${more}`,
        });
        setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 8000);
      }

      if (!settings.showConfirm) {
        dispatch({ type: 'GENERATING_START' });
        dispatch({ type: 'SET_TOAST', payload: '⏳ 正在生成续写草稿…' });
        try {
          const resp = await client.generate(
            settings.folderPath,
            settings.draftWordCount,
            settings.temperature,
            i18n.language,
          );
          dispatch({ type: 'GENERATING_END' });
          dispatch({ type: 'SET_TOAST', payload: `✅ 草稿已保存至：${resp.file_path}` });
          setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
        } catch (err: any) {
          dispatch({ type: 'GENERATING_END' });
          dispatch({ type: 'SET_TOAST', payload: '❌ ' + t('confirmModal.draftFailed') + '：' + (err?.message ?? '') });
          setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 5000);
        }
      } else {
        dispatch({ type: 'CONFIRM_OPEN' });
      }
    } catch (err: any) {
      dispatch({ type: 'SET_TOAST', payload: '❌ ' + t('hintCard.error') + '：' + (err?.message ?? '') });
      setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 5000);
    }
  }, [settings, generating, dispatch, dirty, currentFile, editorText, mode, hintLoading]);

  // ── Global F2 ──
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === settings.shortcutKey && document.activeElement?.tagName !== 'INPUT') {
        e.preventDefault();
        handleF2();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [handleF2, settings.shortcutKey]);

  // ── Focus mode: Esc to exit ──
  useEffect(() => {
    if (!focusMode) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') dispatch({ type: 'FOCUS_TOGGLE' });
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [focusMode, dispatch]);

  // ── Hint keyboard: Esc dismiss ──
  useEffect(() => {
    if (!hintText && !hintReasoning) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        console.log('[HINT] Esc dismissed');
        setHintText('');
        setHintReasoning('');
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [hintText]);

  const handleHintDismiss = useCallback(() => {
    console.log('[HINT] Button dismissed');
    setHintText('');
    setHintReasoning('');
  }, []);

  // Track hintText changes for debugging
  useEffect(() => {
    console.log('[HINT] hintText changed:', hintText ? `${hintText.slice(0, 30)}...` : '(empty)');
  }, [hintText]);

  // ── Counts ──
  const charCount = editorText.replace(/\s/g, '').length;

  // ── Font size control ──
  const increaseFont = () => setFontSize((s) => Math.min(s + 2, 28));
  const decreaseFont = () => setFontSize((s) => Math.max(s - 2, 10));

  return (
    <div className="nf-app">
      {/* Toolbar */}
      {!focusMode && (
        <div className="nf-toolbar">
          <div className="nf-toolbar-left">
            <span className="nf-toolbar-title">📝 NextFrame</span>
            {settings.folderPath && (
              <>
                <button
                  className="nf-mode-btn"
                  onClick={() => dispatch({ type: 'SETTINGS_UPDATE', payload: { folderPath: '' } })}
                  title="切换项目"
                  style={{ fontSize: 12, padding: '3px 8px' }}
                >
                  🏠 {t('settings.project')}
                </button>
                <button
                  className="nf-mode-btn"
                  onClick={() => {
                    fetch(`${settings.backendUrl}/api/system/open-folder`, {
                      method: 'POST',
                      headers: { 'Content-Type': 'application/json' },
                      body: JSON.stringify({ path: settings.folderPath }),
                    });
                  }}
                  title={t('historyPanel.openFile')}
                  style={{ fontSize: 12, padding: '3px 6px', marginLeft: 2 }}
                >
                  📂
                </button>
              </>
            )}
              <div className="nf-mode-switch">
              <button
                className={`nf-mode-btn ${mode === 'hint' ? 'active' : ''}`}
                onClick={() => setMode('hint')}
                title={t('toolbar.hint') + '：' + settings.shortcutKey + ' ' + t('toolbar.f2Hint')}
              >
                💡 {t('toolbar.hint')}
              </button>
              <button
                className={`nf-mode-btn ${mode === 'memory' ? 'active' : ''}`}
                onClick={() => setMode('memory')}
                title={t('toolbar.memory') + '：' + settings.shortcutKey + ' ' + t('toolbar.f2Memory')}
              >
                📚 {t('toolbar.memory')}
              </button>
              <button
                className={`nf-mode-btn ${mode === 'draft' ? 'active' : ''}`}
                onClick={() => setMode('draft')}
                title={t('toolbar.draft') + '：' + settings.shortcutKey + ' ' + t('toolbar.f2Draft')}
              >
                📄 {t('toolbar.draft')}
              </button>
            </div>
            <button
              className="nf-mode-btn nf-params-btn"
              onClick={() => setHistoryOpen(true)}
              title={t('toolbar.history')}
            >
              📋
            </button>
            <button
              className="nf-mode-btn nf-params-btn"
              onClick={() => setParamsOpen((v) => !v)}
              title={t('toolbar.params')}
            >
              🎚️
            </button>
            <span className="nf-toolbar-hint">
              {t('toolbar.f2Prefix')} <kbd>{settings.shortcutKey}</kbd> {mode === 'hint' ? t('toolbar.f2Hint') : mode === 'memory' ? t('toolbar.f2Memory') : t('toolbar.f2Draft')} · <kbd>Ctrl+S</kbd>
            </span>
          </div>
          <div className="nf-toolbar-right">
            {currentFile && (
              <span className="nf-toolbar-file" title={currentFile.path}>
                📄 {currentFile.name}{dirty ? ' ●' : ''}
              </span>
            )}
            <span className="nf-toolbar-stat">⏱ {elapsedStr}</span>
            <span className="nf-toolbar-stat">{charCount.toLocaleString()} 字</span>
          </div>
        </div>
      )}

      {focusMode && (
        <div className="nf-focus-bar">
          <span className="nf-focus-hint">NextFrame · Esc {t('toolbar.focusOff')}</span>
          <span className="nf-focus-count">
            {currentFile && `${currentFile.name} · `}{charCount.toLocaleString()} 字
          </span>
        </div>
      )}

      {/* Main area: sidebar + editor */}
      <div className="nf-main">
        {!settings.folderPath ? (
          <ProjectScreen onProjectOpen={() => {}} />
        ) : (
          <div className="nf-workspace">
            {!focusMode && (
              <FileSidebar
                currentFilePath={currentFile?.path ?? null}
                onFileSelect={handleFileSelect}
                onNewFile={handleNewFile}
              />
            )}
            <div className="nf-editor">
              <div className={`nf-editor-tools ${focusMode ? 'nf-editor-tools-focus' : ''}`}>
                <button className="nf-editor-tool-btn" onClick={decreaseFont} title="缩小字号">A⁻</button>
                <span className="nf-editor-tool-label">{fontSize}px</span>
                <button className="nf-editor-tool-btn" onClick={increaseFont} title="放大字号">A⁺</button>
                <span className="nf-editor-tool-sep" />
                {currentFile && (
                  <button
                    className="nf-editor-tool-btn"
                    onClick={() => saveFile(currentFile.path, editorText).then((ok) => {
                      if (ok) (window as any).__nf_reload_files?.();
                    })}
                    title={t('toolbar.save') + " (Ctrl+S)"}
                  >
                    💾
                  </button>
                )}
                <button
                  className="nf-editor-tool-btn"
                  onClick={() => dispatch({ type: 'FOCUS_TOGGLE' })}
                  title={focusMode ? t('toolbar.focusOff') : t('toolbar.focusOn')}
                >
                  {focusMode ? t('toolbar.focusOff') : t('toolbar.focusOn')}
                </button>
              </div>
              {/* Hint card */}
              {(hintText || hintReasoning || hintLoading) && (
                <HintCard
                  text={hintText}
                  reasoning={hintReasoning}
                  loading={hintLoading}
                  onDismiss={handleHintDismiss}
                  cacheHitTokens={cacheHitTokens}
                  cacheMissTokens={cacheMissTokens}
                />
              )}
              <textarea
                ref={editorRef}
                className="nf-editor-textarea"
                style={{ fontSize: `${fontSize}px` }}
                value={editorText}
                onChange={(e) => handleEditorChange(e.target.value)}
                placeholder={currentFile ? t('hintCard.empty') : t('hintCard.empty')}
                spellCheck={false}
                autoFocus
              />
            </div>
          </div>
        )}
      </div>

      {!focusMode && <StatusBar onSettingsOpen={() => setSettingsOpen(true)} onMonitorOpen={() => setMonitorOpen(true)} />}

      <ConfirmModal />
      <SettingsPanel open={settingsOpen} onClose={() => setSettingsOpen(false)} />
      <QuickParams open={paramsOpen} onClose={() => setParamsOpen(false)} mode={mode} />
      <HistoryPanel open={historyOpen} onClose={() => setHistoryOpen(false)} />
      <DraftMonitor open={monitorOpen} onClose={() => setMonitorOpen(false)} />
      <Toast />
    </div>
  );
}

export default App;
