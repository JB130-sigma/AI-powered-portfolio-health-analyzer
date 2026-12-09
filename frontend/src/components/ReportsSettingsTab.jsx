import { useEffect, useState } from 'react';
import { Database, Download, FileText, RefreshCw, Save, Trash2 } from 'lucide-react';
import { api, downloadBlob } from '../api/client';
import { ErrorAlert } from './UiPrimitives';

export default function ReportsSettingsTab({
  user,
  portfolio,
  onUserUpdated,
  onPortfoliosChanged,
}) {
  const [fullName, setFullName] = useState(user?.full_name || '');
  const [riskProfile, setRiskProfile] = useState(user?.risk_profile || 'MODERATE');
  const [portName, setPortName] = useState(portfolio?.name || '');
  const [portDesc, setPortDesc] = useState(portfolio?.description || '');
  const [etlStatus, setEtlStatus] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    setFullName(user?.full_name || '');
    setRiskProfile(user?.risk_profile || 'MODERATE');
  }, [user]);

  useEffect(() => {
    setPortName(portfolio?.name || '');
    setPortDesc(portfolio?.description || '');
  }, [portfolio]);

  useEffect(() => {
    api.getEtlStatus().then(setEtlStatus).catch(() => {});
  }, []);

  async function handleSaveProfile(e) {
    e.preventDefault();
    setError('');
    setMsg('');
    setBusy(true);
    try {
      const updated = await api.updateMe({ full_name: fullName, risk_profile: riskProfile });
      onUserUpdated(updated);
      setMsg('Profile & risk preferences saved. Health scores will reflect updated risk target.');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleUpdatePortfolio(e) {
    e.preventDefault();
    if (!portfolio) return;
    setError('');
    setMsg('');
    setBusy(true);
    try {
      await api.updatePortfolio(portfolio.id, { name: portName, description: portDesc });
      await onPortfoliosChanged();
      setMsg('Portfolio updated.');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleDeletePortfolio() {
    if (!portfolio) return;
    if (!window.confirm(`Delete portfolio "${portfolio.name}" and all its transactions?`)) return;
    setError('');
    try {
      await api.deletePortfolio(portfolio.id);
      await onPortfoliosChanged(true);
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleDownload(type, format) {
    if (!portfolio) return;
    setError('');
    try {
      if (format === 'pdf') {
        await downloadBlob(`/portfolios/${portfolio.id}/reports/pdf`, `portfolio_${portfolio.id}_full_report.pdf`);
      } else {
        await downloadBlob(
          `/portfolios/${portfolio.id}/reports/csv?report_type=${type}`,
          `portfolio_${portfolio.id}_${type}_report.csv`
        );
      }
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleRunEtl() {
    setError('');
    setMsg('');
    setBusy(true);
    try {
      const res = await api.runEtl(true);
      const st = await api.getEtlStatus();
      setEtlStatus(st);
      setMsg(
        res.status === 'SKIPPED'
          ? res.message
          : `ETL completed: inserted ${res.result?.inserted ?? 0} new NAV rows.`
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <ErrorAlert message={error} onDismiss={() => setError('')} />
      {msg && (
        <div className="bg-emerald-950/60 border border-emerald-800 text-emerald-200 rounded-xl px-4 py-3 text-sm">
          {msg}
        </div>
      )}

      {/* Reports Export */}
      {portfolio && (
        <div className="bg-slate-900/90 border border-slate-800 rounded-xl p-5">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
            <div>
              <h3 className="text-sm font-semibold text-white">Export Financial Reports</h3>
              <p className="text-xs text-slate-400">Download verified PDF and CSV reports for {portfolio.name}</p>
            </div>
            <button
              type="button"
              onClick={() => handleDownload('full', 'pdf')}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold text-xs cursor-pointer"
            >
              <FileText className="w-4 h-4" />
              Download Full PDF Report
            </button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
            {[
              ['summary', 'Portfolio Summary CSV'],
              ['performance', 'Fund Performance CSV'],
              ['transactions', 'Transactions CSV'],
              ['risk', 'Risk Analysis CSV'],
              ['health', 'Portfolio Health CSV'],
            ].map(([rtype, label]) => (
              <button
                key={rtype}
                type="button"
                onClick={() => handleDownload(rtype, 'csv')}
                className="flex items-center justify-center gap-1.5 px-3 py-2.5 rounded-lg bg-slate-950 border border-slate-800 hover:border-emerald-500/50 text-xs text-slate-200 cursor-pointer"
              >
                <Download className="w-3.5 h-3.5 text-emerald-400" />
                {label}
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* User Profile */}
        <form onSubmit={handleSaveProfile} className="bg-slate-900/90 border border-slate-800 rounded-xl p-5 space-y-4">
          <h3 className="text-sm font-semibold text-white">User Profile &amp; Risk Target</h3>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Email</label>
            <input
              type="email"
              disabled
              value={user?.email || ''}
              className="w-full px-3 py-2 bg-slate-950/60 border border-slate-800 rounded-lg text-sm text-slate-500"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-300 mb-1">Full Name</label>
            <input
              type="text"
              required
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-300 mb-1">Risk Profile</label>
            <select
              value={riskProfile}
              onChange={(e) => setRiskProfile(e.target.value)}
              className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
            >
              <option value="CONSERVATIVE">CONSERVATIVE</option>
              <option value="MODERATE">MODERATE</option>
              <option value="AGGRESSIVE">AGGRESSIVE</option>
            </select>
          </div>
          <button
            type="submit"
            disabled={busy}
            className="inline-flex items-center gap-2 px-4 py-2 bg-indigo-500 hover:bg-indigo-400 text-white text-xs font-semibold rounded-lg cursor-pointer"
          >
            <Save className="w-3.5 h-3.5" />
            Save Profile
          </button>
        </form>

        {/* Portfolio Management */}
        {portfolio && (
          <form onSubmit={handleUpdatePortfolio} className="bg-slate-900/90 border border-slate-800 rounded-xl p-5 space-y-4">
            <h3 className="text-sm font-semibold text-white">Portfolio Settings</h3>
            <div>
              <label className="block text-xs text-slate-300 mb-1">Portfolio Name</label>
              <input
                type="text"
                required
                value={portName}
                onChange={(e) => setPortName(e.target.value)}
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
              />
            </div>
            <div>
              <label className="block text-xs text-slate-300 mb-1">Description</label>
              <textarea
                rows={3}
                value={portDesc}
                onChange={(e) => setPortDesc(e.target.value)}
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
              />
            </div>
            <div className="flex items-center justify-between pt-1">
              <button
                type="submit"
                disabled={busy}
                className="inline-flex items-center gap-2 px-4 py-2 bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-semibold rounded-lg cursor-pointer"
              >
                <Save className="w-3.5 h-3.5" />
                Update Portfolio
              </button>
              <button
                type="button"
                onClick={handleDeletePortfolio}
                className="inline-flex items-center gap-1.5 px-3 py-2 bg-rose-950/60 border border-rose-800 text-rose-300 hover:text-white text-xs rounded-lg cursor-pointer"
              >
                <Trash2 className="w-3.5 h-3.5" />
                Delete Portfolio
              </button>
            </div>
          </form>
        )}
      </div>

      {/* ETL Pipeline Status */}
      {etlStatus && (
        <div className="bg-slate-900/90 border border-slate-800 rounded-xl p-5">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
            <div className="flex items-center gap-2.5">
              <Database className="w-4 h-4 text-emerald-400" />
              <div>
                <h3 className="text-sm font-semibold text-white">AMFI NAV Data Pipeline Status</h3>
                <p className="text-xs text-slate-400">
                  {etlStatus.scheme_count.toLocaleString()} schemes · {etlStatus.nav_record_count.toLocaleString()} NAV records ·{' '}
                  {etlStatus.min_nav_date} to {etlStatus.max_nav_date}
                </p>
              </div>
            </div>
            <button
              type="button"
              disabled={busy}
              onClick={handleRunEtl}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-medium text-white cursor-pointer"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${busy ? 'animate-spin' : ''}`} />
              Sync Latest AMFI NAVs
            </button>
          </div>
          <div className="text-xs text-slate-400 space-y-1">
            <div>
              Auto Daily NAV Sync:{' '}
              <span className={etlStatus.auto_etl_enabled ? 'text-emerald-400 font-medium' : 'text-slate-300'}>
                {etlStatus.auto_etl_enabled
                  ? `Enabled (checks every ${etlStatus.poll_interval_minutes} min while server runs)`
                  : 'Disabled'}
              </span>
              {etlStatus.is_syncing && <span className="ml-2 text-amber-300">(Syncing now...)</span>}
            </div>
            <div>
              Discrepancies logged (immutable history preserved): {etlStatus.discrepancy_count} · Quarantined/Rejected:{' '}
              {etlStatus.rejected_count}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
