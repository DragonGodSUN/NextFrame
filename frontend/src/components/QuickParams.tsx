import { useApp, useDispatch } from '../context/AppContext';
import './QuickParams.css';

interface Props {
  open: boolean;
  onClose: () => void;
  mode: 'hint' | 'draft';
}

export function QuickParams({ open, onClose, mode }: Props) {
  const { settings } = useApp();
  const dispatch = useDispatch();

  if (!open) return null;

  const update = (patch: Partial<typeof settings>) => {
    dispatch({ type: 'SETTINGS_UPDATE', payload: patch });
  };

  return (
    <div className="nf-params-overlay" onClick={onClose}>
      <div className="nf-params" onClick={(e) => e.stopPropagation()}>
        <div className="nf-params-header">
          <span>🎚️ 参数调节</span>
          <button className="nf-settings-close" onClick={onClose}>✕</button>
        </div>

        {/* Temperature — both modes */}
        <label className="nf-params-label">
          温度
          <div className="nf-params-row">
            <input
              type="range"
              min={0}
              max={2.0}
              step={0.1}
              value={settings.temperature}
              onChange={(e) => update({ temperature: Number(e.target.value) })}
            />
            <span className="nf-params-value">{settings.temperature}</span>
          </div>
          <span className="nf-params-desc">
            {settings.temperature < 0.5 ? '保守稳定' : settings.temperature < 1.0 ? '略有变化' : settings.temperature < 1.5 ? '创意发散' : '狂野随机'}
          </span>
        </label>

        {/* Hint length — hint mode only */}
        {mode === 'hint' && (
          <label className="nf-params-label">
            提示字数
            <div className="nf-params-row">
              <input
                type="range"
                min={20}
                max={500}
                step={10}
                value={settings.hintWordCount}
                onChange={(e) => update({ hintWordCount: Number(e.target.value) } as any)}
              />
              <span className="nf-params-value">{settings.hintWordCount}</span>
            </div>
            <span className="nf-params-desc">模型实际 token 消耗 ≈ {Math.round(settings.hintWordCount / 0.6)} tokens</span>
          </label>
        )}

        {/* Draft word count — draft mode only */}
        {mode === 'draft' && (
          <label className="nf-params-label">
            草稿字数<br /><span className="nf-params-token-hint">≈ {Math.round(settings.draftWordCount * 0.6)} tokens</span>
            <div className="nf-params-row">
              <input
                type="range"
                min={500}
                max={10000}
                step={100}
                value={settings.draftWordCount}
                onChange={(e) => update({ draftWordCount: Number(e.target.value) })}
              />
              <span className="nf-params-value">{settings.draftWordCount.toLocaleString()}</span>
            </div>
          </label>
        )}

        {/* Confirm toggle — draft mode only */}
        {mode === 'draft' && (
          <label className="nf-params-toggle">
            <input
              type="checkbox"
              checked={settings.showConfirm}
              onChange={(e) => update({ showConfirm: e.target.checked })}
            />
            <span>草稿生成前进行确认</span>
          </label>
        )}

        <div className="nf-params-footer">
          <span className="nf-params-mode-badge">
            {mode === 'hint' ? '💡 提示模式' : '📄 草稿模式'}
          </span>
        </div>
      </div>
    </div>
  );
}
