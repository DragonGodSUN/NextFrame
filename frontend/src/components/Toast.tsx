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

  return (
    <div className="nf-toast" onClick={() => dispatch({ type: 'SET_TOAST', payload: null })}>
      {text}
    </div>
  );
}
