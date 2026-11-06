/**
 * Hint / draft generation hook — owns the F2 trigger and its four-mode
 * dispatch (hint / memory / guide / draft), plus the hint card state.
 *
 * Extracted from App.tsx:236-493 (handleF2). Behaviour is preserved
 * verbatim — only the shape changes (one function → internal private
 * functions runHintMode / runMemoryMode / runGuideMode / runDraftMode).
 *
 * Inputs:
 *   - editor     : editor domain (text, ref, dirty, setEditorText)
 *   - saveFile   : from useFileManager, used to flush before generation
 *   - mode       : 'hint' | 'memory' | 'guide' | 'draft'
 *
 * Outputs:
 *   - trigger()  : the F2 handler (debounced, guards on loading)
 *   - hintText / hintReasoning / hintLoading / hintUsage
 *   - dismissHint()
 */

import { useState, useCallback, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { getClient } from '../api/client';
import { saveHintRemote } from '../api/hintStore';
import { streamFromBackend } from '../api/stream';
import type { HintUsage } from '../api/stream';
import { useApp, useDispatch } from '../context/AppContext';
import { truncateAtBoundary } from '../utils/contextLimit';
import type { HintResponse } from '@nextframe/shared';
import type { UseEditorResult } from './useEditor';

export type EditorMode = 'draft' | 'guide' | 'hint' | 'memory';

/** Over-limit warning state while the confirmation dialog is open. */
export interface ContextWarning {
  /** Context length in chars that triggered the warning. */
  actual: number;
  /** Configured cap in chars. */
  limit: number;
}

export type ContextWarningChoice = 'truncate' | 'full' | 'cancel';

/** Map a non-streaming HintResponse onto the card's usage shape. */
const usageFromResponse = (resp: HintResponse): HintUsage => ({
  promptTokens: resp.prompt_tokens ?? 0,
  completionTokens: resp.completion_tokens ?? 0,
  cacheHitTokens: resp.cache_hit_tokens ?? 0,
  cacheMissTokens: resp.cache_miss_tokens ?? 0,
});

export interface UseHintGenerationResult {
  trigger: () => Promise<void>;
  hintText: string;
  hintReasoning: string;
  hintLoading: boolean;
  /** Token usage of the last prediction; null until one reports numbers. */
  hintUsage: HintUsage | null;
  dismissHint: () => void;
  /** Non-null while the over-limit warning dialog should be shown. */
  contextWarning: ContextWarning | null;
  /** Resolve the warning dialog. */
  resolveContextWarning: (choice: ContextWarningChoice) => void;
}

export function useHintGeneration(
  editor: UseEditorResult,
  saveFile: (filePath: string, content: string) => Promise<boolean>,
  mode: EditorMode,
): UseHintGenerationResult {
  const { settings, generating } = useApp();
  const { t, i18n } = useTranslation();
  const dispatch = useDispatch();

  const [hintText, setHintText] = useState('');
  const [hintReasoning, setHintReasoning] = useState('');
  const [hintLoading, setHintLoading] = useState(false);
  const [hintUsage, setHintUsage] = useState<HintUsage | null>(null);
  const [contextWarning, setContextWarning] = useState<ContextWarning | null>(null);

  const lastF2 = useRef(0);
  // Pending send action parked while the over-limit warning is open.
  const pendingOverLimitRef = useRef<((choice: 'truncate' | 'full') => void) | null>(null);

  /** Gate editor-text contexts on the configured preceding-text cap. */
  const gateContext = useCallback(
    (context: string, send: (finalContext: string) => void): boolean => {
      const limit = settings.hintContextLimit;
      if (limit > 0 && context.length > limit) {
        pendingOverLimitRef.current = (choice) => {
          send(choice === 'truncate' ? truncateAtBoundary(context, limit) : context);
        };
        setContextWarning({ actual: context.length, limit });
        return false;
      }
      send(context);
      return true;
    },
    [settings.hintContextLimit],
  );

  const resolveContextWarning = useCallback((choice: ContextWarningChoice) => {
    const action = pendingOverLimitRef.current;
    pendingOverLimitRef.current = null;
    setContextWarning(null);
    if (!action || choice === 'cancel') return;
    action(choice);
  }, []);

  // ── Hint mode: lightweight, no folder needed ──
  const sendHint = useCallback(async (context: string) => {
    setHintLoading(true);
    setHintText('');
    setHintReasoning('');
    setHintUsage(null);
    setHintUsage(null);

    if (settings.hintStreaming) {
      streamFromBackend(
        `${settings.backendUrl}/api/hint/stream`,
        {
          context,
          temperature: settings.temperature,
          hint_word_count: settings.hintWordCount,
          lang: i18n.language,
          folder_path: settings.folderPath || null,
          use_setup_prefix: settings.setupPrefixHint,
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
          onDone: (fullText, reasoningText, usage) => {
            setHintLoading(false);
            setHintUsage(usage ?? null);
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
            setHintText('（' + t('hintCard.error') + '：' + msg.slice(0, 80) + '）');
          },
        },
      );
      return;
    }
    try {
      const client = getClient(settings.backendUrl);
      const resp = await client.hint(
        context,
        settings.temperature,
        settings.hintWordCount,
        i18n.language,
        settings.folderPath || null,
        settings.setupPrefixHint,
      );
      const text = resp.hint_text?.trim();
      const reasoning = resp.reasoning_text?.trim() || '';
      setHintUsage(usageFromResponse(resp));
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
    } catch {
      setHintLoading(false);
      dispatch({ type: 'SET_TOAST', payload: { key: 'hintCard.error' } });
      setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
    }
  }, [settings, i18n.language, t, dispatch]);

  const runHintMode = useCallback(async () => {
    const ta = editor.editorRef.current;
    const start = ta?.selectionStart ?? 0;
    const end = ta?.selectionEnd ?? editor.editorText.length;
    const hasSelection = start !== end;
    const context = hasSelection
      ? editor.editorText.slice(start, end).trim()
      : editor.editorText.slice(0, end).trim() || ' ';

    if (context.trim().length < 2) {
      setHintText(t('hintCard.empty'));
      return;
    }

    gateContext(context, (finalContext) => { void sendHint(finalContext); });
  }, [editor, t, gateContext, sendHint]);

  // ── Memory-bank mode: preceding chapters + current file ──
  const runMemoryMode = useCallback(async () => {
    if (!settings.folderPath) {
      dispatch({ type: 'SET_TOAST', payload: { key: 'toast.noFolder' } });
      setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
      return;
    }
    if (!editor.currentFile) {
      dispatch({ type: 'SET_TOAST', payload: { key: 'toast.noFile' } });
      setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
      return;
    }
    if (editor.dirty && editor.currentFile) {
      await saveFile(editor.currentFile.path, editor.editorText);
    }

    setHintLoading(true);
    setHintText('');
    setHintReasoning('');
    setHintUsage(null);

    const ta = editor.editorRef.current;
    const cursorPos = settings.memoryContextMode === 'cursor' ? (ta?.selectionEnd ?? editor.editorText.length) : null;

    if (settings.hintStreaming) {
      streamFromBackend(
        `${settings.backendUrl}/api/hint/memory/stream`,
        {
          folder_path: settings.folderPath,
          current_file_path: editor.currentFile.path,
          cursor_char_position: cursorPos,
          start_chapter: settings.memoryStartChapter,
          temperature: settings.temperature,
          hint_word_count: settings.hintWordCount,
          lang: i18n.language,
          use_setup_prefix: settings.setupPrefixMemory,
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
          onDone: (fullText, reasoningText, usage) => {
            setHintLoading(false);
            setHintUsage(usage ?? null);
            if (fullText && settings.folderPath) {
              saveHintRemote(settings.backendUrl, settings.folderPath,
                editor.currentFile!.name, fullText, 'memory', settings.temperature, reasoningText || '');
            } else if (!reasoningText) {
              setHintText('（' + t('hintCard.noContent') + '）');
            }
          },
          onError: (msg) => {
            setHintLoading(false);
            setHintText('（' + t('hintCard.error') + '：' + msg.slice(0, 80) + '）');
          },
        },
      );
      return;
    }
    try {
      const client = getClient(settings.backendUrl);
      const resp = await client.memoryHint(
        settings.folderPath, editor.currentFile.path, cursorPos,
        settings.memoryStartChapter, settings.temperature,
        settings.hintWordCount, i18n.language,
        settings.setupPrefixMemory,
      );
      const text = resp.hint_text?.trim();
      const reasoning = resp.reasoning_text?.trim() || '';
      setHintUsage(usageFromResponse(resp));
      if (text) {
        setHintText(text);
        setHintReasoning(reasoning);
        setHintLoading(false);
        if (settings.folderPath) {
          saveHintRemote(settings.backendUrl, settings.folderPath,
            editor.currentFile!.name, text, 'memory', settings.temperature, reasoning);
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
      const msg = err?.message || err?.detail || '';
      setHintText('（' + t('hintCard.error') + '：' + (msg.slice(0, 60) || '') + '）');
    }
  }, [editor, settings, i18n.language, t, dispatch, saveFile]);

  // ── Guidance mode: writing suggestions instead of prose continuation ──
  // Two context flavors, chosen in QuickParams (guideContextMode):
  //   'cursor' — selection wins, else text before the caret (server trims to 4000)
  //   'memory' — preceding chapters via the memory-context builder on the server
  const runGuideMode = useCallback(async () => {
    const useMemory = settings.guideContextMode === 'memory';

    if (useMemory) {
      if (!settings.folderPath) {
        dispatch({ type: 'SET_TOAST', payload: { key: 'toast.noFolder' } });
        setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
        return;
      }
      if (!editor.currentFile) {
        dispatch({ type: 'SET_TOAST', payload: { key: 'toast.noFile' } });
        setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
        return;
      }
      if (editor.dirty && editor.currentFile) {
        await saveFile(editor.currentFile.path, editor.editorText);
      }
    }

    setHintLoading(true);
    setHintText('');
    setHintReasoning('');
    setHintUsage(null);

    const ta = editor.editorRef.current;
    const start = ta?.selectionStart ?? 0;
    const end = ta?.selectionEnd ?? editor.editorText.length;
    const context = useMemory
      ? ''
      : (start !== end
        ? editor.editorText.slice(start, end).trim()
        : editor.editorText.slice(0, end).trim() || ' ');

    if (!useMemory && context.trim().length < 2) {
      setHintText(t('guideCard.empty'));
      setHintLoading(false);
      return;
    }

    const historyContext = useMemory ? editor.currentFile!.name : context.slice(-200);
    const cursorPos = settings.memoryContextMode === 'cursor'
      ? (ta?.selectionEnd ?? editor.editorText.length)
      : null;

    const sendGuide = (finalContext: string) => {
      setHintLoading(true);
      setHintText('');
      setHintReasoning('');
      setHintUsage(null);

      if (settings.hintStreaming) {
        streamFromBackend(
          `${settings.backendUrl}${useMemory ? '/api/hint/guidance/memory/stream' : '/api/hint/guidance/stream'}`,
          useMemory
            ? {
                folder_path: settings.folderPath,
                current_file_path: editor.currentFile!.path,
                cursor_char_position: cursorPos,
                start_chapter: settings.memoryStartChapter,
                temperature: settings.temperature,
                hint_word_count: settings.hintWordCount,
                lang: i18n.language,
                use_setup_prefix: settings.setupPrefixMemory,
              }
            : {
                context: finalContext,
                temperature: settings.temperature,
                hint_word_count: settings.hintWordCount,
                lang: i18n.language,
                folder_path: settings.folderPath || null,
                use_setup_prefix: settings.setupPrefixHint,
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
            onDone: (fullText, reasoningText, usage) => {
              setHintLoading(false);
              setHintUsage(usage ?? null);
              if (fullText) {
                if (settings.folderPath) {
                  saveHintRemote(settings.backendUrl, settings.folderPath,
                    historyContext, fullText, 'guide', settings.temperature, reasoningText || '');
                }
              } else if (!reasoningText) {
                setHintText('（' + t('hintCard.noContent') + '）');
              }
            },
            onError: (msg) => {
              setHintLoading(false);
              setHintText('（' + t('hintCard.error') + '：' + msg.slice(0, 80) + '）');
            },
          },
        );
        return;
      }
      (async () => {
        try {
          const client = getClient(settings.backendUrl);
          const resp = useMemory
            ? await client.guidanceMemory(
                settings.folderPath, editor.currentFile!.path, cursorPos,
                settings.memoryStartChapter, settings.temperature,
                settings.hintWordCount, i18n.language,
                settings.setupPrefixMemory,
              )
            : await client.guidance(
                finalContext, settings.temperature, settings.hintWordCount,
                i18n.language, settings.folderPath || null, settings.setupPrefixHint,
              );
          const text = resp.hint_text?.trim();
          const reasoning = resp.reasoning_text?.trim() || '';
          setHintUsage(usageFromResponse(resp));
          if (text) {
            setHintText(text);
            setHintReasoning(reasoning);
            setHintLoading(false);
            if (settings.folderPath) {
              saveHintRemote(settings.backendUrl, settings.folderPath,
                historyContext, text, 'guide', settings.temperature, reasoning);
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
          const msg = err?.message || err?.detail || '';
          setHintText('（' + t('hintCard.error') + '：' + (msg.slice(0, 60) || '') + '）');
        }
      })();
    };

    if (!useMemory) {
      gateContext(context, sendGuide);
      return;
    }
    sendGuide(context);
  }, [editor, settings, i18n.language, t, dispatch, saveFile, gateContext]);

  // ── Draft mode: folder-based, full context ──
  const runDraftMode = useCallback(async () => {
    if (!settings.folderPath) {
      dispatch({ type: 'SET_TOAST', payload: { key: 'toast.noFolder' } });
      setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
      return;
    }
    if (editor.dirty && editor.currentFile) {
      await saveFile(editor.currentFile.path, editor.editorText);
    }
    try {
      dispatch({ type: 'SET_TOAST', payload: '⏳ 正在生成续写草稿…' });
      const client = getClient(settings.backendUrl);
      const scanResult = await client.scan(settings.folderPath);
      dispatch({ type: 'SCAN_RESULT', payload: scanResult });
      dispatch({ type: 'SET_TOAST', payload: null });

      if (scanResult.has_invalid_files && scanResult.invalid_files.length > 0) {
        const names = scanResult.invalid_files.slice(0, 3).join(', ');
        const more = scanResult.invalid_files.length > 3
          ? ` +${scanResult.invalid_files.length - 3}`
          : '';
        dispatch({ type: 'SET_TOAST', payload: `⚠️ ${t('toast.invalidChapterFiles')}: ${names}${more}` });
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
            settings.setupPrefixDraft,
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
  }, [editor, settings, i18n.language, t, dispatch, saveFile]);

  // ── Trigger ──
  const trigger = useCallback(async () => {
    if (generating || hintLoading) return;
    // A warning dialog is open — ignore further triggers until resolved.
    if (pendingOverLimitRef.current) return;
    if (Date.now() - lastF2.current < 200) return;
    lastF2.current = Date.now();

    if (mode === 'hint') { await runHintMode(); return; }
    if (mode === 'memory') { await runMemoryMode(); return; }
    if (mode === 'guide') { await runGuideMode(); return; }
    await runDraftMode();
  }, [generating, hintLoading, mode, runHintMode, runMemoryMode, runGuideMode, runDraftMode]);

  const dismissHint = useCallback(() => {
    setHintText('');
    setHintReasoning('');
    setHintUsage(null);
  }, []);

  return {
    trigger, hintText, hintReasoning, hintLoading,
    hintUsage, dismissHint,
    contextWarning, resolveContextWarning,
  };
}
