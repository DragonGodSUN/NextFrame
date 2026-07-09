/**
 * Auto-persist hook — combines the periodic file-save timer and the periodic
 * zip-backup timer that were inline effects in App.tsx (200-226).
 *
 * Each timer is independent: auto-save only fires while there is a current
 * file with unsaved edits; auto-backup only fires while a project folder is
 * open. Both become no-ops when their interval is 0.
 */

import { useEffect } from 'react';
import { getClient } from '../api/client';
import { useApp } from '../context/AppContext';
import type { UseEditorResult } from './useEditor';

export function useAutoPersist(editor: UseEditorResult) {
  const { settings } = useApp();

  // ── Auto-save (periodic file save) ──
  useEffect(() => {
    if (!settings.autoSaveIntervalMin || settings.autoSaveIntervalMin <= 0) return;
    const ms = settings.autoSaveIntervalMin * 60_000;
    const timer = setInterval(() => {
      if (editor.currentFile && editor.dirty) {
        getClient(settings.backendUrl)
          .saveFile(editor.currentFile.path, editor.editorText)
          .then(() => editor.setDirty(false))
          .catch(() => {});
      }
    }, ms);
    return () => clearInterval(timer);
  }, [settings.autoSaveIntervalMin, settings.backendUrl, editor]);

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
}