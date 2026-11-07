import { useTranslation } from 'react-i18next';
import { useApp, useDispatch } from '../context/AppContext';
import './Toast.css';

export function Toast() {
  const { toast } = useApp();
  const { t } = useTranslation();
  const dispatch = useDispatch();

  if (!toast) return null;

  const text = typeof toast === 'string'
    ? toast
    : t(toast.key, toast.values ?? {});
  // 告诫语（落子无悔）：副行小字，随机轮播。
  const admonish = typeof toast === 'object' && toast.admonishKey
    ? t(toast.admonishKey)
    : null;

  return (
    <div className="nf-toast" onClick={() => dispatch({ type: 'SET_TOAST', payload: null })}>
      {text}
      {admonish && <span className="nf-toast-admonish">{admonish}</span>}
    </div>
  );
}
