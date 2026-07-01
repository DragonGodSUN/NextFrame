import { useState } from 'react';
import type { ScanResponse, GenerateResponse } from '@nextframe/shared';
import { NextFrameApiError } from '@nextframe/shared';
import { getClient } from '../api/client';
import { useApp, useDispatch } from '../context/AppContext';
import { streamFromBackend } from '../api/stream';
import './ConfirmModal.css';

type ModalState = 'ready' | 'generating' | 'complete' | 'error' | 'exceeded';

export function ConfirmModal() {
  const { settings, scanResult, confirmOpen } = useApp();
  const dispatch = useDispatch();
  const [modalState, setModalState] = useState<ModalState>('ready');
  const [errorMsg, setErrorMsg] = useState('');
  const [lastResponse, setLastResponse] = useState<GenerateResponse | null>(null);
  const [streamingText, setStreamingText] = useState('');
  const [cancelStream, setCancelStream] = useState<(() => void) | null>(null);

  if (!confirmOpen) return null;

  // Determine effective state
  let effectiveState = modalState;
  if (scanResult?.exceeded && modalState === 'ready') {
    effectiveState = 'exceeded';
  }

  const scan = scanResult!;

  // ── Actions ──

  const handleCancel = () => {
    dispatch({ type: 'CONFIRM_CLOSE' });
    setModalState('ready');
    setErrorMsg('');
  };

  const handleGenerate = () => {
    setModalState('generating');
    setStreamingText('');
    dispatch({ type: 'GENERATING_START' });

    const cancel = streamFromBackend(
      `${settings.backendUrl}/api/generate/stream`,
      {
        folder_path: settings.folderPath,
        draft_word_count: settings.draftWordCount,
        temperature: settings.temperature,
      },
      {
        onToken: (_delta, accumulated) => {
          setStreamingText(accumulated);
        },
        onDone: (fullText) => {
          dispatch({ type: 'GENERATING_END' });
          setModalState('complete');
          setLastResponse({
            status: 'ok',
            file_path: '',
            file_name: '',
            draft_content: fullText,
            tokens_used: 0,
            error_code: '',
            error_message: '',
          });
        },
        onError: (msg) => {
          dispatch({ type: 'GENERATING_END' });
          setErrorMsg(msg);
          setModalState('error');
        },
        onSaved: (filepath) => {
          setLastResponse((prev) => prev ? { ...prev, file_path: filepath } : null);
          dispatch({ type: 'SET_TOAST', payload: `✅ 草稿已保存至：${filepath}` });
          setTimeout(() => dispatch({ type: 'SET_TOAST', payload: null }), 3000);
        },
      },
    );
    setCancelStream(() => cancel);
  };

  const handleRetry = () => {
    setModalState('ready');
    setErrorMsg('');
  };

  // ── Render ──

  return (
    <div className="nf-modal-overlay" onClick={handleCancel}>
      <div className="nf-modal" onClick={(e) => e.stopPropagation()}>
        {/* Header */}
        <div className="nf-modal-header">
          <span className="nf-modal-icon">📝</span>
          <span className="nf-modal-title">续写草稿 · 工作确认</span>
        </div>

        {/* Privacy notice */}
        <div className="nf-privacy-notice">
          ⚠️ 章节全文将发送至 DeepSeek 服务器。请确认你信任该服务商。
        </div>

        {/* Exceeded view */}
        {effectiveState === 'exceeded' && (
          <div className="nf-exceeded">
            <div className="nf-exceeded-banner">
              ⚠️⚠️⚠️ 总 token 数（{scan.total_tokens.toLocaleString()}）超出模型上下文上限（{((scan.limit / 1_000_000)).toFixed(0)}M）
            </div>
            <p className="nf-exceeded-hint">请拆分项目文件夹或精简章节后重试。</p>
            <div className="nf-btn-row">
              <button className="nf-btn nf-btn-primary" onClick={handleCancel}>我知道了</button>
            </div>
          </div>
        )}

        {/* Generating view */}
        {effectiveState === 'generating' && (
          <div className="nf-generating">
            <div className="nf-spinner">⏳</div>
            <p className="nf-generating-text">正在生成续写草稿…</p>
            <p className="nf-generating-hint">你可以切换窗口继续写作，完成后会收到通知。</p>
            {streamingText && (
              <div className="nf-streaming-preview">
                {streamingText.slice(-300)}
              </div>
            )}
            <div className="nf-btn-row">
              <button className="nf-btn nf-btn-cancel" onClick={handleCancel}>取消生成</button>
            </div>
          </div>
        )}

        {/* Complete view */}
        {effectiveState === 'complete' && lastResponse && (
          <div className="nf-complete">
            <div className="nf-complete-icon">✅</div>
            <p className="nf-complete-text">草稿已生成</p>
            <p className="nf-complete-path">{lastResponse.file_name}</p>
          </div>
        )}

        {/* Error view */}
        {effectiveState === 'error' && (
          <div className="nf-error">
            <div className="nf-error-icon">❌</div>
            <p className="nf-error-text">生成失败</p>
            <div className="nf-error-detail">{errorMsg}</div>
            <div className="nf-btn-row">
              <button className="nf-btn nf-btn-cancel" onClick={handleCancel}>取消</button>
              <button className="nf-btn nf-btn-primary" onClick={handleRetry}>重试</button>
            </div>
          </div>
        )}

        {/* Ready view */}
        {effectiveState === 'ready' && scan && (
          <>
            {/* Context */}
            <div className="nf-section-title">─── 上下文 ───</div>
            <div className="nf-info-row">项目：{scan.chapters[0]?.path.split(/[\\/]/).slice(-2, -1)[0] || settings.folderPath}</div>
            <div className="nf-info-row">
              章节：共 {scan.chapter_count} 章
              {scan.chapters.length > 0 && <>（{scan.chapters[0].name} ~ {scan.chapters[scan.chapters.length - 1].name}）</>}
            </div>
            <div className="nf-info-row">总词数：约 {scan.total_words.toLocaleString()} ｜ 总 tokens：约 {scan.total_tokens.toLocaleString()}</div>

            {/* Params */}
            <div className="nf-section-title">─── 生成参数 ───</div>
            <div className="nf-info-row">目标字数：{settings.draftWordCount.toLocaleString()} 字</div>
            <div className="nf-info-row">温度：{settings.temperature}</div>
            <div className="nf-info-row">
              续写锚点：文档末尾{scan.chapters.length > 0 && <>（{scan.chapters[scan.chapters.length - 1].name}结尾）</>}
            </div>

            {/* Save location */}
            <div className="nf-section-title">─── 保存位置 ───</div>
            <div className="nf-info-row nf-path">📂 {settings.folderPath}/_续写草稿/</div>

            {/* Warning */}
            <div className="nf-warning">
              ⚠️ 此操作将消耗 token 并写入文件，请确认上下文无误后再执行。
            </div>

            {/* Buttons */}
            <div className="nf-btn-row">
              <button className="nf-btn nf-btn-cancel" onClick={handleCancel}>取消</button>
              <button className="nf-btn nf-btn-confirm" onClick={handleGenerate}>✅ 确认生成</button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
