import { useState } from 'react';
import { Download, Plus, Search, Trash2, Upload } from 'lucide-react';
import { api, downloadBlob } from '../api/client';
import { ErrorAlert, formatINR } from './UiPrimitives';

export default function TransactionsTab({ portfolioId, transactions, onRefresh }) {
  const [searchTerm, setSearchTerm] = useState('');
  const [searchResults, setSearchResults] = useState([]);
  const [searching, setSearching] = useState(false);

  const [selectedScheme, setSelectedScheme] = useState(null);
  const [txType, setTxType] = useState('PURCHASE');
  const [txDate, setTxDate] = useState('2026-09-01');
  const [nav, setNav] = useState('');
  const [units, setUnits] = useState('');
  const [amount, setAmount] = useState('');
  const [charges, setCharges] = useState('0');
  const [notes, setNotes] = useState('');

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  async function handleSchemeSearch(q) {
    setSearchTerm(q);
    if (q.trim().length < 2) {
      setSearchResults([]);
      return;
    }
    setSearching(true);
    try {
      const res = await api.searchSchemes({ q: q.trim(), limit: 12 });
      setSearchResults(res.items || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setSearching(false);
    }
  }

  async function handleSelectScheme(scheme) {
    setSelectedScheme(scheme);
    setSearchTerm(`${scheme.scheme_name} (#${scheme.scheme_code})`);
    setSearchResults([]);
    setError('');
    try {
      const navRes = await api.getNavOnDate(scheme.scheme_code, txDate);
      setNav(String(navRes.nav));
      if (amount && Number(amount) > 0) {
        setUnits((Number(amount) / navRes.nav).toFixed(4));
      }
    } catch {
      if (scheme.latest_nav) {
        setNav(String(scheme.latest_nav));
      }
    }
  }

  async function handleDateChange(newDate) {
    setTxDate(newDate);
    if (selectedScheme && newDate) {
      try {
        const navRes = await api.getNavOnDate(selectedScheme.scheme_code, newDate);
        setNav(String(navRes.nav));
        if (amount && Number(amount) > 0) {
          setUnits((Number(amount) / navRes.nav).toFixed(4));
        }
      } catch {
        // user can enter NAV manually if date precedes stored history
      }
    }
  }

  function handleAmountChange(val) {
    setAmount(val);
    if (nav && Number(nav) > 0 && val && Number(val) > 0) {
      setUnits((Number(val) / Number(nav)).toFixed(6));
    }
  }

  function handleUnitsChange(val) {
    setUnits(val);
    if (nav && Number(nav) > 0 && val && Number(val) > 0) {
      setAmount((Number(val) * Number(nav)).toFixed(2));
    }
  }

  async function handleAddTx(e) {
    e.preventDefault();
    setError('');
    setNotice('');
    if (!selectedScheme) {
      setError('Please search and select a valid mutual fund scheme.');
      return;
    }
    setSubmitting(true);
    try {
      await api.addTransaction(portfolioId, {
        scheme_code: selectedScheme.scheme_code,
        transaction_type: txType,
        transaction_date: txDate,
        nav: Number(nav),
        units: units ? Number(units) : null,
        amount: amount ? Number(amount) : null,
        charges: Number(charges || 0),
        notes: notes || null,
      });
      setNotice('Transaction recorded successfully.');
      setUnits('');
      setAmount('');
      setNotes('');
      await onRefresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDelete(txId) {
    setError('');
    try {
      await api.deleteTransaction(portfolioId, txId);
      await onRefresh();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleCsvUpload(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    setError('');
    setNotice('');
    try {
      const res = await api.importTransactionsCsv(portfolioId, file);
      setNotice(`CSV imported: ${res.imported} added, ${res.skipped_duplicates} duplicate(s) skipped.`);
      await onRefresh();
    } catch (err) {
      setError(err.message);
    } finally {
      e.target.value = '';
    }
  }

  async function handleCsvExport() {
    try {
      await downloadBlob(
        `/portfolios/${portfolioId}/transactions/export-csv`,
        `portfolio_${portfolioId}_transactions.csv`
      );
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="space-y-6">
      <ErrorAlert message={error} onDismiss={() => setError('')} />
      {notice && (
        <div className="bg-emerald-950/60 border border-emerald-800 text-emerald-200 rounded-xl px-4 py-3 text-sm">
          {notice}
        </div>
      )}

      {/* Add Transaction Form */}
      <div className="bg-slate-900/90 border border-slate-800 rounded-xl p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div>
            <h3 className="text-sm font-semibold text-white">Record Mutual Fund Transaction</h3>
            <p className="text-xs text-slate-400">
              Search from {'>'}16,500 AMFI schemes; historical NAV auto-fills when available
            </p>
          </div>
          <div className="flex items-center gap-2">
            <label className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-medium text-slate-200 cursor-pointer">
              <Upload className="w-3.5 h-3.5" />
              Import CSV
              <input type="file" accept=".csv" onChange={handleCsvUpload} className="hidden" />
            </label>
            <button
              type="button"
              onClick={handleCsvExport}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-medium text-slate-200 cursor-pointer"
            >
              <Download className="w-3.5 h-3.5" />
              Export CSV
            </button>
          </div>
        </div>

        <form onSubmit={handleAddTx} className="space-y-4">
          <div className="relative">
            <label className="block text-xs font-medium text-slate-300 mb-1">Mutual Fund Scheme</label>
            <div className="relative">
              <Search className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
              <input
                type="text"
                value={searchTerm}
                onChange={(e) => handleSchemeSearch(e.target.value)}
                placeholder="Type scheme name, code, or ISIN (e.g. UTI Nifty 50, Axis, HDFC)..."
                className="w-full pl-9 pr-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white focus:outline-none focus:border-emerald-500"
              />
            </div>
            {(searching || searchResults.length > 0) && (
              <div className="absolute z-30 mt-1 w-full bg-slate-900 border border-slate-700 rounded-xl shadow-2xl max-h-60 overflow-y-auto">
                {searching && <div className="px-4 py-2 text-xs text-slate-400">Searching schemes...</div>}
                {searchResults.map((s) => (
                  <button
                    key={s.scheme_code}
                    type="button"
                    onClick={() => handleSelectScheme(s)}
                    className="w-full text-left px-4 py-2.5 hover:bg-slate-800 border-b border-slate-800/70 last:border-0"
                  >
                    <div className="text-xs font-medium text-white">
                      {s.scheme_name} {s.plan ? `(${s.plan})` : ''}
                    </div>
                    <div className="text-[11px] text-slate-400">
                      #{s.scheme_code} · {s.amc} · {s.scheme_category || 'N/A'} · Latest NAV:{' '}
                      {s.latest_nav ? `₹${s.latest_nav}` : 'N/A'}
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1">Type</label>
              <select
                value={txType}
                onChange={(e) => setTxType(e.target.value)}
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
              >
                <option value="PURCHASE">PURCHASE</option>
                <option value="SIP">SIP</option>
                <option value="REDEMPTION">REDEMPTION</option>
                <option value="DIVIDEND">DIVIDEND</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1">Date</label>
              <input
                type="date"
                required
                value={txDate}
                onChange={(e) => handleDateChange(e.target.value)}
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1">NAV (₹)</label>
              <input
                type="number"
                step="0.0001"
                min="0.0001"
                required
                value={nav}
                onChange={(e) => setNav(e.target.value)}
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white tabular-nums"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1">Amount (₹)</label>
              <input
                type="number"
                step="0.01"
                min="0.01"
                required
                value={amount}
                onChange={(e) => handleAmountChange(e.target.value)}
                placeholder="10000"
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white tabular-nums"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1">Units</label>
              <input
                type="number"
                step="0.000001"
                min="0.000001"
                required
                value={units}
                onChange={(e) => handleUnitsChange(e.target.value)}
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white tabular-nums"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1">Charges (₹)</label>
              <input
                type="number"
                step="0.01"
                min="0"
                value={charges}
                onChange={(e) => setCharges(e.target.value)}
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white tabular-nums"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <input
              type="text"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Optional notes (e.g. Monthly SIP installment)"
              className="flex-1 min-w-[220px] px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white"
            />
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-2 px-4 py-2 bg-emerald-500 hover:bg-emerald-400 disabled:opacity-60 text-slate-950 font-semibold rounded-lg text-sm cursor-pointer"
            >
              <Plus className="w-4 h-4" />
              {submitting ? 'Saving...' : 'Add Transaction'}
            </button>
          </div>
        </form>
      </div>

      {/* Transaction Ledger */}
      <div className="bg-slate-900/90 border border-slate-800 rounded-xl overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-800 flex items-center justify-between">
          <h3 className="text-sm font-semibold text-white">Transaction History ({transactions.length})</h3>
          <span className="text-xs text-slate-400">CSV format: scheme_code, transaction_type, transaction_date, nav, units, amount</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-950/70 text-slate-400 uppercase tracking-wider">
              <tr>
                <th className="px-4 py-3">Date</th>
                <th className="px-4 py-3">Type</th>
                <th className="px-4 py-3">Scheme</th>
                <th className="px-4 py-3 text-right">NAV</th>
                <th className="px-4 py-3 text-right">Units</th>
                <th className="px-4 py-3 text-right">Amount</th>
                <th className="px-4 py-3 text-right">Charges</th>
                <th className="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80">
              {transactions.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-8 text-center text-slate-400">
                    No transactions recorded for this portfolio yet.
                  </td>
                </tr>
              ) : (
                transactions.map((t) => (
                  <tr key={t.id} className="hover:bg-slate-800/40">
                    <td className="px-4 py-3 tabular-nums text-slate-300">{t.transaction_date}</td>
                    <td className="px-4 py-3">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                          t.transaction_type === 'REDEMPTION'
                            ? 'bg-rose-500/15 text-rose-300'
                            : t.transaction_type === 'DIVIDEND'
                              ? 'bg-amber-500/15 text-amber-300'
                              : 'bg-emerald-500/15 text-emerald-300'
                        }`}
                      >
                        {t.transaction_type}
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <div className="text-slate-100 font-medium">{t.scheme_name}</div>
                      <div className="text-[11px] text-slate-500">#{t.scheme_code}</div>
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-slate-300">₹{Number(t.nav).toFixed(4)}</td>
                    <td className="px-4 py-3 text-right tabular-nums text-slate-200">{Number(t.units).toFixed(4)}</td>
                    <td className="px-4 py-3 text-right tabular-nums font-medium text-white">{formatINR(t.amount)}</td>
                    <td className="px-4 py-3 text-right tabular-nums text-slate-400">{formatINR(t.charges)}</td>
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        onClick={() => handleDelete(t.id)}
                        className="text-slate-400 hover:text-rose-400 p-1 cursor-pointer"
                        title="Delete transaction"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
