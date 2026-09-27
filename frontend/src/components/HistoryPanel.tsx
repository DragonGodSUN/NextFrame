import { useState, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { useApp } from '../context/AppContext';
import {
  listHints, readHint, clearHintsRemote,
  extractHintText, extractContext, extractMode, extractReasoning, splitReasoning, parseHintTime,
  type HintItem,
} from '../api/hintStore';
import './HistoryPanel.css';

interface Props {
  open: boolean;
  onClose: () => void;
}

interface DraftItem {
  name: string; path: string; preview: string;
  char_count: number; modified: string;
}

type Tab = 'hints' | 'drafts';

export function HistoryPanel({ open, onClose }: Props) {
  const { settings } = useApp();
  const { t } = useTranslation();
  const [tab, setTab] = useState<Tab>('hints');
  const [hints, setHints] = useState<HintItem[]>([]);
  const [drafts, setDrafts] = useState<DraftItem[]>([]);
  const [selectedHint, setSelectedHint] = useState<HintItem | null>(null);
  const [selectedDraft, setSelectedDraft] = useState<DraftItem | null>(null);
  const [hintContent, setHintContent] = useState('');
  const [draftContent, setDraftContent] = useState('');
  const [clearStep, setClearStep] = useState(0);

  useEffect(() => {
    if (!open || !settings.folderPath) return;
    setSelectedHint(null); setSelectedDraft(null); setClearStep(0);
    loadHints();
    loadDrafts();
  }, [open, settings.folderPath]);

  const loadHints = async () => {
    const data = await listHints(settings.backendUrl, settings.folderPath);
    setHints(data);
  };
  const loadDrafts = async () => {
    try {
      const resp = await fetch(`${settings.backendUrl}/api/drafts?folder_path=${encodeURIComponent(settings.folderPath)}`);
      const data = await resp.json();
      setDrafts(data.drafts || []);
    } catch { setDrafts([]); }
  };

  const openHint = async (h: HintItem) => {
    setSelectedHint(h);
    const c = await readHint(settings.backendUrl, h.path);
    setHintContent(c || h.content);
  };
  const openDraft = async (d: DraftItem) => {
    setSelectedDraft(d);
    try {
      const resp = await fetch(`${settings.backendUrl}/api/drafts/read?file_path=${encodeURIComponent(d.path)}`);
      const data = await resp.json();
      setDraftContent(data.content || '');
    } catch { setDraftContent('[读取失败]'); }
  };

  const handleClear = async () => {
    if (clearStep === 0) { setClearStep(1); setTimeout(() => setClearStep(0), 3000); return; }
    await clearHintsRemote(settings.backendUrl, settings.folderPath);
    setHints([]);
    setClearStep(0);
  };

  const handleExport = () => {
    const url = `${settings.backendUrl}/api/hints/export?folder_path=${encodeURIComponent(settings.folderPath)}`;
    window.open(url, '_blank');
  };

  if (!open) return null;

  const fmt = (iso: string) => {
    const d = new Date(iso);
    const p = (n: number) => String(n).padStart(2, '0');
    return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  };
  const isDetail = !!(selectedHint || selectedDraft);

  return (
    <div className="nf-hist-overlay" onClick={onClose}>
      <div className="nf-hist" onClick={(e) => e.stopPropagation()}>
        <div className="nf-hist-header">
          <div className="nf-hist-tabs">
            <button className={`nf-hist-tab ${tab === 'hints' ? 'active' : ''}`}
              onClick={() => { setTab('hints'); setSelectedDraft(null); }}>{t('historyPanel.hints')}</button>
            <button className={`nf-hist-tab ${tab === 'drafts' ? 'active' : ''}`}
              onClick={() => { setTab('drafts'); setSelectedHint(null); }}>{t('historyPanel.drafts')}</button>
          </div>
          <div className="nf-hist-hactions">
            {tab === 'hints' && hints.length > 0 && !isDetail && (
              <>
                <button className="nf-hist-export" onClick={handleExport} title={t('historyPanel.export')}>{t('historyPanel.export')}</button>
                <button className={`nf-hist-clear ${clearStep === 1 ? 'nf-hist-clear-confirm' : ''}`}
                  onClick={handleClear}>{clearStep === 0 ? t('historyPanel.clear') : t('historyPanel.confirmClear')}</button>
              </>
            )}
            <button className="nf-hist-close" onClick={onClose}>✕</button>
          </div>
        </div>

        <div className="nf-hist-body">
          {/* Hint detail */}
          {tab === 'hints' && selectedHint && (
            <div className="nf-hist-detail">
              <button className="nf-hist-back" onClick={() => setSelectedHint(null)}>{t('historyPanel.back')}</button>
              <div className="nf-hist-dmeta">
                {parseHintTime(selectedHint.name, selectedHint.modified)} · {extractMode(selectedHint.content) === 'draft' ? '📄' : extractMode(selectedHint.content) === 'guide' ? '🧭' : '💡'}
              </div>
              <div className="nf-hist-dctx">{t('historyPanel.context')}：{extractContext(hintContent)}</div>
              {extractReasoning(hintContent) && (
                <div className="nf-hist-dreasoning">
                  <div className="nf-hist-dreasoning-label">🧠 {t('historyPanel.reasoning')}</div>
                  <div className="nf-hist-dreasoning-text">
                    {splitReasoning(extractReasoning(hintContent)).map((p, i) => (
                      <p key={i}>{p}</p>
                    ))}
                  </div>
                </div>
              )}
              <div className="nf-hist-dtext">{extractHintText(hintContent)}</div>
            </div>
          )}

          {/* Draft detail */}
          {tab === 'drafts' && selectedDraft && (
            <div className="nf-hist-detail">
              <button className="nf-hist-back" onClick={() => { setSelectedDraft(null); setDraftContent(''); }}>{t('historyPanel.back')}</button>
              <div className="nf-hist-dname">{selectedDraft.name}</div>
              <div className="nf-hist-dmeta">{fmt(selectedDraft.modified)} · {selectedDraft.char_count.toLocaleString()} 字</div>
              <button className="nf-hist-open" onClick={() => {
                fetch(`${settings.backendUrl}/api/system/open-folder`, {
                  method: 'POST', headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({ path: selectedDraft.path }),
                }).catch(() => {});
              }}>📂 打开文件夹</button>
              <div className="nf-hist-dtext">{draftContent || '加载中…'}</div>
            </div>
          )}

          {/* Hint list */}
          {tab === 'hints' && !selectedHint && (
            hints.length === 0 ? (
              <div className="nf-hist-empty">{t('historyPanel.empty')}<br /><span>{t('historyPanel.emptyHint')}</span></div>
            ) : hints.map((h) => (
              <div key={h.path} className="nf-hist-item" onClick={() => openHint(h)}>
                <div className="nf-hist-itime">{parseHintTime(h.name, h.modified)}</div>
                <div className="nf-hist-ipreview">{extractHintText(h.content).slice(0, 80)}</div>
                <div className="nf-hist-imeta">{extractMode(h.content) === 'draft' ? '📄' : extractMode(h.content) === 'guide' ? '🧭' : '💡'} · {h.preview.slice(0, 40)}</div>
              </div>
            ))
          )}

          {/* Draft list */}
          {tab === 'drafts' && !selectedDraft && (
            drafts.length === 0 ? (
              <div className="nf-hist-empty">{t('historyPanel.empty')}<br /><span>{t('historyPanel.emptyHint')}</span></div>
            ) : drafts.map((d) => (
              <div key={d.path} className="nf-hist-item" onClick={() => openDraft(d)}>
                <div className="nf-hist-iname">{d.name}</div>
                <div className="nf-hist-imeta">{fmt(d.modified)} · {d.char_count.toLocaleString()} 字</div>
                <div className="nf-hist-ipreview">{d.preview}</div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
