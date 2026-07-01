import { useApp, useDispatch } from '../context/AppContext';
import './Toast.css';

export function Toast() {
  const { toast } = useApp();
  const dispatch = useDispatch();

  if (!toast) return null;

  return (
    <div className="nf-toast" onClick={() => dispatch({ type: 'SET_TOAST', payload: null })}>
      {toast}
    </div>
  );
}
