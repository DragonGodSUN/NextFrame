import { StrictMode, useEffect, Component, type ReactNode } from 'react'
import './i18n'; // must be before App import
import { createRoot } from 'react-dom/client'
import { AppProvider, useApp } from './context/AppContext'
import App from './App'
import './index.css'

// ── Error boundary to prevent black screen ──
class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  render() {
    if (this.state.error) {
      return (
        <div style={{
          height: '100vh', display: 'flex', flexDirection: 'column',
          alignItems: 'center', justifyContent: 'center',
          background: 'var(--nf-bg)', color: 'var(--nf-text)',
          fontFamily: 'var(--nf-font-mono)',
          padding: 40, gap: 16,
        }}>
          <div style={{ fontSize: 48 }}>⚠️</div>
          <div style={{ fontSize: 18, fontWeight: 700 }}>应用错误</div>
          <div style={{
            fontSize: 13, color: 'var(--nf-accent-red)', maxWidth: 600, textAlign: 'center',
            whiteSpace: 'pre-wrap', wordBreak: 'break-word',
            background: 'var(--nf-surface)', padding: '16px 20px', borderRadius: 12,
            border: '1px solid var(--nf-border)',
          }}>
            {this.state.error.message}
          </div>
          <div style={{ fontSize: 11, color: 'var(--nf-text-faint)', marginTop: 8 }}>
            请打开浏览器控制台查看完整堆栈
          </div>
          <button
            onClick={() => this.setState({ error: null })}
            style={{
              marginTop: 12, padding: '8px 24px', border: 'none',
              borderRadius: 10, background: 'var(--nf-gradient-accent)', color: 'white',
              cursor: 'pointer', fontSize: 13, fontWeight: 600,
              boxShadow: 'var(--nf-glow-accent)',
            }}
          >
            重试
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

function Root() {
  return (
    <ErrorBoundary>
      <AppProvider>
        <ThemeSync />
        <App />
      </AppProvider>
    </ErrorBoundary>
  );
}

function ThemeSync() {
  const { theme } = useApp();
  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
  }, [theme]);
  return null;
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
)
