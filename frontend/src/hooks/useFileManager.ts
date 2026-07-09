/**
 * File CRUD hook — owns select/new/save logic and bridges to the editor.
 *
 * Extracted from App.tsx:114-173. Replaces the old
 * `(window as any).__nf_reload_files?.()` global hack with an explicit
 * `reloadFiles` callback that App wires up via a FileSidebar ref.
 */

import { useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import type { FileInfo } from '@nextframe/shared';
import { getClient } from '../api/client';
import { useApp, useDispatch } from '../context/AppContext';
import type { UseEditorResult } from './useEditor';

export interface UseFileManagerResult {
  handleFileSelect: (file: FileInfo) => Promise<void>;
  handleNewFile: () => Promise<void>;
  saveFile: (filePath: string, content: string) => Promise<boolean>;
}

export function useFileManager(
  editor: UseEditorResult,
  reloadFiles: () => void,
): UseFileManagerResult {
  const { settings } = useApp();
  const { t } = useTranslation();
  const dispatch = useDispatch();

  const saveFile = useCallback(async (filePath: string, content: string) => {
    try {
      const client = getClient(settings.backendUrl);
      await client.saveFile(filePath, content);
      editor.setDirty(false);
      return true;
    } catch (err: any) {
      dispatch({ type: 'SET_TOAST', payload: t('hintCard.error') + '：' + (err?.message ?? '') });
      setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
      return false;
    }
  }, [settings.backendUrl, dispatch, editor, t]);

  const handleFileSelect = useCallback(async (file: FileInfo) => {
    if (editor.dirty && editor.currentFile) {
      await saveFile(editor.currentFile.path, editor.editorText);
    }
    try {
      const client = getClient(settings.backendUrl);
      const resp = await client.readFile(file.path);
      editor.setEditorText(resp.content);
      editor.setCurrentFile(file);
      editor.setDirty(false);
    } catch (err: any) {
      dispatch({ type: 'SET_TOAST', payload: '❌ ' + t('hintCard.error') + ': ' + (err?.message || '') });
      setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
    }
  }, [editor, saveFile, settings.backendUrl, dispatch, t]);

  const handleNewFile = useCallback(async () => {
    if (!settings.folderPath) return;
    if (editor.dirty && editor.currentFile) {
      await saveFile(editor.currentFile.path, editor.editorText);
    }
    try {
      const client = getClient(settings.backendUrl);
      const resp = await client.createFile(settings.folderPath, '新章节');
      reloadFiles();
      editor.setCurrentFile({
        name: resp.name,
        stem: resp.stem,
        path: resp.path,
        index: 0,
        char_count: 0,
        size_bytes: 0,
        modified: resp.modified,
      });
      editor.setEditorText('');
      editor.setDirty(false);
      dispatch({ type: 'SET_TOAST', payload: `✅ 已创建：${resp.name}` });
      setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 2000);
    } catch (err: any) {
      dispatch({ type: 'SET_TOAST', payload: '❌ ' + t('hintCard.error') + ': ' + (err?.message || '') });
      setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
    }
  }, [settings.folderPath, settings.backendUrl, editor, saveFile, reloadFiles, dispatch, t]);

  return { handleFileSelect, handleNewFile, saveFile };
}