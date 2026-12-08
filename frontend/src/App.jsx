import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  Bot,
  FolderPlus,
  LayoutDashboard,
  ListOrdered,
  LogOut,
  Menu,
  Settings,
  ShieldCheck,
  X,
} from 'lucide-react';
import { api, getToken, setToken } from './api/client';
import AdvisorTab from './components/AdvisorTab';
import AuthView from './components/AuthView';
import OverviewTab from './components/OverviewTab';
import ReportsSettingsTab from './components/ReportsSettingsTab';
import RiskHealthTab from './components/RiskHealthTab';
import TransactionsTab from './components/TransactionsTab';
import { EmptyState, ErrorAlert, LoadingPanel } from './components/UiPrimitives';

const NAV_ITEMS = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'transactions', label: 'Transactions', icon: ListOrdered },
  { id: 'risk-health', label: 'Risk & Health', icon: ShieldCheck },
  { id: 'advisor', label: 'AI Advisor', icon: Bot },
  { id: 'reports', label: 'Reports & Settings', icon: Settings },
];

export default function App() {
  const [user, setUser] = useState(null);
  const [booting, setBooting] = useState(true);
  const [authError, setAuthError] = useState('');
  const [activeTab, setActiveTab] = useState('overview');
  const [mobileMenu, setMobileMenu] = useState(false);

  const [portfolios, setPortfolios] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [newPortName, setNewPortName] = useState('');
  const [showNewModal, setShowNewModal] = useState(false);

  const [overview, setOverview] = useState(null);
  const [summary, setSummary] = useState(null);
  const [history, setHistory] = useState(null);
  const [risk, setRisk] = useState(null);
  const [health, setHealth] = useState(null);
  const [transactions, setTransactions] = useState([]);
  const [loadingData, setLoadingData] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const hashParams = new URLSearchParams(window.location.hash.replace(/^#/, ''));
    const hashToken = hashParams.get('token');
    if (hashToken) {
      setToken(hashToken);
      window.history.replaceState(null, '', window.location.pathname + window.location.search);
    }

    const queryParams = new URLSearchParams(window.location.search);
    const errParam = queryParams.get('auth_error');
    if (errParam) {
      setAuthError(errParam);
      queryParams.delete('auth_error');
      const remaining = queryParams.toString();
      window.history.replaceState(null, '', window.location.pathname + (remaining ? `?${remaining}` : ''));
    }

    const tok = hashToken || getToken();
    if (!tok) {
      setBooting(false);
      return;
    }
    api
      .getMe()
      .then((u) => setUser(u))
      .catch(() => setToken(null))
      .finally(() => setBooting(false));
  }, []);

  const loadPortfolios = useCallback(async (resetSelection = false) => {
    try {
      const [list, ov] = await Promise.all([api.listPortfolios(), api.getOverview()]);
      setPortfolios(list);
      setOverview(ov);
      if (list.length === 0) {
        setSelectedId(null);
      } else if (resetSelection || !selectedId || !list.some((p) => p.id === selectedId)) {
        setSelectedId(list[0].id);
      }
    } catch (err) {
      setError(err.message);
    }
  }, [selectedId]);

  const loadSelectedPortfolioData = useCallback(async (pid) => {
    if (!pid) return;
    setLoadingData(true);
    setError('');
    try {
      const [s, h, r, hs, txs, ov] = await Promise.all([
        api.getPortfolioSummary(pid),
        api.getPortfolioHistory(pid),
        api.getRiskAnalytics(pid),
        api.getHealthScore(pid),
        api.listTransactions(pid),
        api.getOverview(),
      ]);
      setSummary(s);
      setHistory(h);
      setRisk(r);
      setHealth(hs);
      setTransactions(txs);
      setOverview(ov);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingData(false);
    }
  }, []);

  useEffect(() => {
    if (user) {
      loadPortfolios();
    }
  }, [user, loadPortfolios]);

  useEffect(() => {
    if (user && selectedId) {
      loadSelectedPortfolioData(selectedId);
    }
  }, [user, selectedId, loadSelectedPortfolioData]);

  async function handleCreatePortfolio(e) {
    e.preventDefault();
    if (!newPortName.trim()) return;
    setError('');
    try {
      const created = await api.createPortfolio({ name: newPortName.trim() });
      setNewPortName('');
      setShowNewModal(false);
      await loadPortfolios();
      setSelectedId(created.id);
    } catch (err) {
      setError(err.message);
    }
  }

  function handleLogout() {
    setToken(null);
    setUser(null);
    setPortfolios([]);
    setSelectedId(null);
  }

  if (booting) {
    return (
      <div className="min-h-screen bg-slate-950 flex items-center justify-center p-6">
        <LoadingPanel message="Loading Portfolio healthAnalyzer..." />
      </div>
    );
  }

  if (!user) {
    return <AuthView onAuthenticated={(u) => setUser(u)} initialError={authError} />;
  }

  const activePortfolio = portfolios.find((p) => p.id === selectedId) || null;

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col md:flex-row">
      {/* Sidebar */}
      <aside
        className={`${
          mobileMenu ? 'fixed inset-0 z-40 flex' : 'hidden md:flex'
        } md:w-64 flex-col bg-slate-900 border-r border-slate-800 shrink-0`}
      >
        <div className="p-5 border-b border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center">
              <Activity className="w-4 h-4 text-emerald-400" />
            </div>
            <div>
              <div className="text-sm font-bold text-white">Portfolio healthAnalyzer</div>
              <div className="text-[11px] text-slate-400">Mutual Fund AI</div>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setMobileMenu(false)}
            className="md:hidden text-slate-400 hover:text-white"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Portfolio Switcher */}
        <div className="p-4 border-b border-slate-800 space-y-2">
          <div className="flex items-center justify-between text-[11px] uppercase tracking-wider text-slate-400">
            <span>Active Portfolio</span>
            <button
              type="button"
              onClick={() => setShowNewModal(true)}
              className="text-emerald-400 hover:text-emerald-300 inline-flex items-center gap-1 cursor-pointer"
            >
              <FolderPlus className="w-3.5 h-3.5" /> New
            </button>
          </div>
          {portfolios.length > 0 ? (
            <select
              value={selectedId || ''}
              onChange={(e) => setSelectedId(Number(e.target.value))}
              className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white"
            >
              {portfolios.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          ) : (
            <p className="text-xs text-slate-500">No portfolios yet</p>
          )}
        </div>

        <nav className="flex-1 p-3 space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  setActiveTab(item.id);
                  setMobileMenu(false);
                }}
                className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-medium transition cursor-pointer ${
                  active
                    ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
                    : 'text-slate-400 hover:text-white hover:bg-slate-800/60'
                }`}
              >
                <Icon className="w-4 h-4" />
                {item.label}
              </button>
            );
          })}
        </nav>

        <div className="p-4 border-t border-slate-800 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5 min-w-0">
            {user.avatar_url && (
              <img
                src={user.avatar_url}
                alt={user.full_name}
                referrerPolicy="no-referrer"
                className="w-7 h-7 rounded-full border border-slate-700 shrink-0"
              />
            )}
            <div className="min-w-0">
              <div className="text-xs font-medium text-white truncate">{user.full_name}</div>
              <div className="text-[11px] text-slate-400 truncate">{user.risk_profile}</div>
            </div>
          </div>
          <button
            type="button"
            onClick={handleLogout}
            title="Sign out"
            className="text-slate-400 hover:text-rose-400 p-1.5 cursor-pointer shrink-0"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-14 border-b border-slate-800 px-4 md:px-6 flex items-center justify-between bg-slate-900/50">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenu(true)}
              className="md:hidden text-slate-300 hover:text-white"
            >
              <Menu className="w-5 h-5" />
            </button>
            <h2 className="text-sm font-semibold text-white">
              {NAV_ITEMS.find((i) => i.id === activeTab)?.label}
              {activePortfolio ? ` — ${activePortfolio.name}` : ''}
            </h2>
          </div>
          <div className="text-xs text-slate-400 hidden sm:block">
            {health?.overall_score !== null && health?.overall_score !== undefined && (
              <span>
                Health Score: <strong className="text-emerald-400">{health.overall_score}/100</strong>
              </span>
            )}
          </div>
        </header>

        <main className="flex-1 p-4 md:p-6 max-w-7xl w-full mx-auto space-y-6">
          <ErrorAlert message={error} onDismiss={() => setError('')} />

          {portfolios.length === 0 ? (
            <EmptyState
              icon={FolderPlus}
              title="Create your first mutual fund portfolio"
              description="Organize your investments across separate portfolios (e.g., Core SIPs, Retirement, Tax Saver ELSS) and analyze each one with real AMFI NAVs."
              action={
                <button
                  type="button"
                  onClick={() => setShowNewModal(true)}
                  className="px-4 py-2 bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold rounded-lg text-sm cursor-pointer"
                >
                  Create Portfolio
                </button>
              }
            />
          ) : loadingData && !summary ? (
            <LoadingPanel />
          ) : (
            <>
              {activeTab === 'overview' && (
                <OverviewTab
                  summary={summary}
                  risk={risk}
                  history={history}
                  overview={overview}
                  onNavigate={setActiveTab}
                />
              )}
              {activeTab === 'transactions' && (
                <TransactionsTab
                  portfolioId={selectedId}
                  transactions={transactions}
                  onRefresh={() => loadSelectedPortfolioData(selectedId)}
                />
              )}
              {activeTab === 'risk-health' && <RiskHealthTab risk={risk} health={health} />}
              {activeTab === 'advisor' && <AdvisorTab portfolioId={selectedId} />}
              {activeTab === 'reports' && (
                <ReportsSettingsTab
                  user={user}
                  portfolio={activePortfolio}
                  onUserUpdated={(u) => {
                    setUser(u);
                    if (selectedId) loadSelectedPortfolioData(selectedId);
                  }}
                  onPortfoliosChanged={(reset) => loadPortfolios(Boolean(reset))}
                />
              )}
            </>
          )}
        </main>
      </div>

      {/* Create Portfolio Modal */}
      {showNewModal && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <form
            onSubmit={handleCreatePortfolio}
            className="w-full max-w-sm bg-slate-900 border border-slate-700 rounded-xl p-5 space-y-4"
          >
            <h3 className="text-base font-semibold text-white">New Portfolio</h3>
            <input
              type="text"
              required
              autoFocus
              value={newPortName}
              onChange={(e) => setNewPortName(e.target.value)}
              placeholder="e.g., Long Term Wealth SIP"
              className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowNewModal(false)}
                className="px-3.5 py-2 text-xs text-slate-300 hover:text-white cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="px-4 py-2 bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold text-xs rounded-lg cursor-pointer"
              >
                Create
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
