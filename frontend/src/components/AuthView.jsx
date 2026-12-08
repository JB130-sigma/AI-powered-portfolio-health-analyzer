import { useEffect, useRef, useState } from 'react';
import { Activity, Lock, ShieldCheck } from 'lucide-react';
import { api, setToken } from '../api/client';
import { ErrorAlert } from './UiPrimitives';

function GoogleLogo() {
  return (
    <svg className="w-5 h-5 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z"
      />
      <path
        fill="#34A853"
        d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z"
      />
      <path
        fill="#FBBC05"
        d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z"
      />
      <path
        fill="#EA4335"
        d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z"
      />
    </svg>
  );
}

export default function AuthView({ onAuthenticated, initialError = '' }) {
  const [googleConfig, setGoogleConfig] = useState(null);
  const [loadingConfig, setLoadingConfig] = useState(true);
  const [signingIn, setSigningIn] = useState(false);
  const [error, setError] = useState(initialError);
  const gsiContainerRef = useRef(null);

  useEffect(() => {
    setError(initialError);
  }, [initialError]);

  useEffect(() => {
    api
      .getGoogleConfig()
      .then((cfg) => setGoogleConfig(cfg))
      .catch((err) => setError(err.message))
      .finally(() => setLoadingConfig(false));
  }, []);

  // Load Google Identity Services button if client_id is set without client_secret
  useEffect(() => {
    if (!googleConfig?.google_enabled || googleConfig.oauth_redirect_enabled || !googleConfig.client_id) {
      return;
    }

    const initGsi = () => {
      if (!window.google?.accounts?.id || !gsiContainerRef.current) return;
      window.google.accounts.id.initialize({
        client_id: googleConfig.client_id,
        callback: async (response) => {
          setError('');
          setSigningIn(true);
          try {
            const authRes = await api.loginWithGoogleCredential(response.credential);
            setToken(authRes.access_token);
            onAuthenticated(authRes.user);
          } catch (err) {
            setError(err.message);
          } finally {
            setSigningIn(false);
          }
        },
      });
      gsiContainerRef.current.innerHTML = '';
      window.google.accounts.id.renderButton(gsiContainerRef.current, {
        theme: 'outline',
        size: 'large',
        width: 360,
        text: 'continue_with',
        shape: 'pill',
      });
    };

    if (window.google?.accounts?.id) {
      initGsi();
      return;
    }

    const script = document.createElement('script');
    script.src = 'https://accounts.google.com/gsi/client';
    script.async = true;
    script.defer = true;
    script.onload = initGsi;
    document.head.appendChild(script);
  }, [googleConfig, onAuthenticated]);

  function handleGoogleRedirect() {
    if (!googleConfig?.oauth_redirect_enabled) {
      setError(
        'Google OAuth is not configured yet. Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to your .env file and restart the server.'
      );
      return;
    }
    setSigningIn(true);
    const nextUrl = encodeURIComponent(window.location.origin);
    window.location.href = `/api/v1/auth/google/login?next_url=${nextUrl}`;
  }

  return (
    <div className="min-h-screen bg-slate-950 flex items-center justify-center px-4 py-12">
      <div className="w-full max-w-md bg-slate-900 border border-slate-800 rounded-2xl p-8 shadow-2xl">
        <div className="flex items-center gap-3 mb-6">
          <div className="w-11 h-11 rounded-xl bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center">
            <Activity className="w-6 h-6 text-emerald-400" />
          </div>
          <div>
            <h1 className="text-xl font-bold text-white">Portfolio healthAnalyzer</h1>
            <p className="text-xs text-slate-400">AI-Based Mutual Fund Analytics Platform</p>
          </div>
        </div>

        <div className="mb-6">
          <h2 className="text-base font-semibold text-white">Sign in to your account</h2>
          <p className="text-xs text-slate-400 mt-1">
            Securely access your mutual fund portfolios, XIRR engine, risk analytics, and AI advisor.
          </p>
        </div>

        <ErrorAlert message={error} onDismiss={() => setError('')} />

        <div className="mt-5 space-y-4">
          {loadingConfig ? (
            <div className="w-full py-3 rounded-xl bg-slate-950 border border-slate-800 text-center text-xs text-slate-400">
              Checking Google Sign-In configuration...
            </div>
          ) : googleConfig?.google_enabled && !googleConfig?.oauth_redirect_enabled ? (
            <div className="flex justify-center" ref={gsiContainerRef} />
          ) : (
            <button
              type="button"
              onClick={handleGoogleRedirect}
              disabled={signingIn}
              className="w-full py-3 px-4 bg-white hover:bg-slate-100 disabled:opacity-60 text-slate-900 font-semibold rounded-xl text-sm flex items-center justify-center gap-3 shadow-md transition cursor-pointer"
            >
              <GoogleLogo />
              <span>{signingIn ? 'Redirecting to Google...' : 'Continue with Google'}</span>
            </button>
          )}

          {!loadingConfig && !googleConfig?.google_enabled && (
            <div className="bg-amber-950/40 border border-amber-800/70 rounded-xl p-4 text-xs text-amber-200 space-y-2">
              <div className="font-semibold flex items-center gap-1.5 text-amber-300">
                <Lock className="w-3.5 h-3.5" />
                Google OAuth Credentials Required
              </div>
              <p className="text-amber-200/90 leading-relaxed">
                Add <code className="text-white">GOOGLE_CLIENT_ID</code> and{' '}
                <code className="text-white">GOOGLE_CLIENT_SECRET</code> to <code className="text-white">.env</code>, and
                register this Authorized Redirect URI in Google Cloud Console:
              </p>
              <div className="bg-slate-950/80 border border-slate-800 rounded-lg px-2.5 py-1.5 font-mono text-[11px] text-emerald-300 break-all">
                {googleConfig?.redirect_uri || 'http://127.0.0.1:8000/api/v1/auth/google/callback'}
              </div>
            </div>
          )}
        </div>

        <div className="mt-8 pt-4 border-t border-slate-800 space-y-2 text-xs text-slate-400">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" />
            <span>Verified OIDC authentication with per-user portfolio isolation.</span>
          </div>
          <p className="text-[11px] text-slate-500">
            Backed by real AMFI Scheme Master &amp; PostgreSQL Historical NAVs.
          </p>
        </div>
      </div>
    </div>
  );
}
