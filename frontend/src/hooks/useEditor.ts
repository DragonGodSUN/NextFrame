/**
 * Editor state hook — holds the textarea text (with debounced localStorage
 * auto-save via useAutoSave), the "current file" identity, the dirty flag,
 * and the font-size knob.
 *
 * Extracted from App.tsx so the editor domain (text + file tracking + font)
 * is a single self-contained unit of state. App owns the layout; this hook
 * owns the editing surface.
 */

import { useState, useCallback, useRef, useEffect } from 'react';
import { useAutoSave } from './useAutoSave';
import type { FileInfo } from '@nextframe/shared';

export interface UseEditorResult {
  editorText: string;
  setEditorText: ReturnType<typeof useAutoSave>[1];
  editorRef: React.RefObject<HTMLTextAreaElement | null>;
  currentFile: FileInfo | null;
  setCurrentFile: (f: FileInfo | null) => void;
  dirty: boolean;
  setDirty: (v: boolean) => void;
  fontSize: number;
  setFontSize: React.Dispatch<React.SetStateAction<number>>;
  handleEditorChange: (value: string) => void;
  charCount: number;
}

export function useEditor(folderPath: string): UseEditorResult {
  const [editorText, setEditorText] = useAutoSave();
  const editorRef = useRef<HTMLTextAreaElement>(null);
  const [currentFile, setCurrentFile] = useState<FileInfo | null>(null);
  const [dirty, setDirty] = useState(false);
  const [fontSize, setFontSize] = useState(16);

  // Reset the editing surface when the project switches — matches the
  // historical App.tsx behaviour of clearing text/file/dirty on folderPath
  // change so unrelated content never leaks between projects.
  useEffect(() => {
    setCurrentFile(null);
    setEditorText('');
    setDirty(false);
  }, [folderPath, setEditorText]);

  const handleEditorChange = useCallback((value: string) => {
    setEditorText(value);
    if (currentFile && !dirty) setDirty(true);
  }, [currentFile, dirty, setEditorText]);

  const charCount = editorText.replace(/\s/g, '').length;

  return {
    editorText, setEditorText, editorRef,
    currentFile, setCurrentFile, dirty, setDirty,
    fontSize, setFontSize, handleEditorChange, charCount,
  };
}