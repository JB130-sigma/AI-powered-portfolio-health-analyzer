import {
  Area,
  AreaChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AlertCircle, Layers, PlusCircle } from 'lucide-react';
import { EmptyState, MetricCard, formatINR, formatPct } from './UiPrimitives';

const CHART_COLORS = ['#10b981', '#6366f1', '#f59e0b', '#ec4899', '#06b6d4', '#8b5cf6'];

export default function OverviewTab({ summary, risk, history, overview, onNavigate }) {
  if (!summary || !summary.has_transactions) {
    return (
      <EmptyState
        icon={Layers}
        title="No mutual fund transactions yet"
        description="Add a purchase or SIP transaction (or import a CSV) to compute XIRR, CAGR, asset allocation, risk analytics, and your portfolio health score."
        action={
          <button
            type="button"
            onClick={() => onNavigate('transactions')}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-sm font-semibold cursor-pointer"
          >
            <PlusCircle className="w-4 h-4" />
            Add First Transaction
          </button>
        }
      />
    );
  }

  const assetData = risk?.asset_allocation || [];
  const activeHoldings = summary.holdings.filter((h) => h.units_held > 0);
  const pnlTone =
    summary.unrealized_pnl === null
      ? 'warning'
      : summary.unrealized_pnl >= 0
        ? 'positive'
        : 'negative';

  return (
    <div className="space-y-6">
      {(summary.has_incomplete_valuation || summary.has_stale_nav) && (
        <div className="bg-amber-950/50 border border-amber-700/70 rounded-xl p-4 text-xs text-amber-200 flex items-start gap-2.5">
          <AlertCircle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
          <div>
            {summary.has_incomplete_valuation && (
              <p>One or more holdings have MISSING_NAV (no NAV records exist on or before valuation date). Totals omit unvalued schemes rather than fabricating prices.</p>
            )}
            {summary.has_stale_nav && (
              <p>Carry-forward NAV policy active: one or more holdings rely on NAVs older than 7 days.</p>
            )}
          </div>
        </div>
      )}

      {/* Top KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        <MetricCard
          label="Current Valuation"
          value={summary.current_market_value !== null ? formatINR(summary.current_market_value) : 'Incomplete'}
          subtext={`Cost Basis: ${formatINR(summary.cost_basis_remaining)}`}
          tooltip="Market value of active FIFO units multiplied by each fund's latest verified AMFI NAV."
        />
        <MetricCard
          label="Total Invested"
          value={formatINR(summary.total_invested_gross)}
          subtext={`Redeemed: ${formatINR(summary.total_redeemed_net)}`}
          tooltip="Gross capital deployed across all Purchase & SIP transactions including applicable charges."
        />
        <MetricCard
          label="Unrealized P&L"
          value={summary.unrealized_pnl !== null ? formatINR(summary.unrealized_pnl) : 'Incomplete'}
          subtext={`Realized P&L: ${formatINR(summary.realized_pnl)}`}
          tone={pnlTone}
          tooltip="Paper profit/loss on currently held FIFO lots; Realized P&L reflects closed lots."
        />
        <MetricCard
          label="Portfolio XIRR"
          value={formatPct(summary.xirr_pct, true)}
          subtext={`Abs Return: ${formatPct(summary.absolute_return_pct, true)}`}
          tone={summary.xirr_pct >= 0 ? 'positive' : 'negative'}
          tooltip="Extended Internal Rate of Return (annualized) accounting for exact transaction dates & amounts."
        />
        <MetricCard
          label="Portfolio CAGR"
          value={formatPct(summary.cagr_pct, true)}
          subtext={`Active Funds: ${summary.holdings_count}`}
          tone={summary.cagr_pct >= 0 ? 'positive' : 'neutral'}
          tooltip="Compound Annual Growth Rate of remaining cost basis to current market value (requires >= 30 days)."
        />
      </div>

      {/* Charts Row */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 bg-slate-900/90 border border-slate-800 rounded-xl p-5">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-sm font-semibold text-white">Historical Portfolio Valuation</h3>
              <p className="text-xs text-slate-400">Market value vs invested cost basis over time</p>
            </div>
            <span className="text-xs text-slate-400">As of {summary.effective_nav_date || summary.as_of_date}</span>
          </div>
          {history?.points?.length > 1 ? (
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={history.points}>
                  <defs>
                    <linearGradient id="mvFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#10b981" stopOpacity={0.35} />
                      <stop offset="95%" stopColor="#10b981" stopOpacity={0.0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="date" tick={{ fill: '#94a3b8', fontSize: 11 }} minTickGap={24} />
                  <YAxis tick={{ fill: '#94a3b8', fontSize: 11 }} width={70} tickFormatter={(v) => `₹${(v / 1000).toFixed(0)}k`} />
                  <Tooltip
                    contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', fontSize: '12px' }}
                    formatter={(val, name) => [formatINR(val), name === 'market_value' ? 'Market Value' : 'Cost Basis']}
                  />
                  <Area type="monotone" dataKey="market_value" stroke="#10b981" fill="url(#mvFill)" strokeWidth={2} />
                  <Area type="monotone" dataKey="cost_basis" stroke="#6366f1" fill="none" strokeDasharray="4 4" strokeWidth={1.75} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="h-64 flex items-center justify-center text-xs text-slate-400">
              Need at least 2 NAV valuation dates to plot portfolio performance history.
            </div>
          )}
        </div>

        <div className="bg-slate-900/90 border border-slate-800 rounded-xl p-5 flex flex-col">
          <h3 className="text-sm font-semibold text-white">Asset Allocation</h3>
          <p className="text-xs text-slate-400 mb-3">AMFI SEBI category classification</p>
          {assetData.length > 0 ? (
            <>
              <div className="h-44">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={assetData}
                      dataKey="allocation_pct"
                      nameKey="asset_class"
                      innerRadius={45}
                      outerRadius={72}
                      paddingAngle={3}
                    >
                      {assetData.map((entry, idx) => (
                        <Cell key={entry.asset_class} fill={CHART_COLORS[idx % CHART_COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip
                      contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', fontSize: '12px' }}
                      formatter={(val) => [`${val}%`, 'Weight']}
                    />
                  </PieChart>
                </ResponsiveContainer>
              </div>
              <div className="space-y-2 mt-2">
                {assetData.map((a, idx) => (
                  <div key={a.asset_class} className="flex items-center justify-between text-xs">
                    <div className="flex items-center gap-2">
                      <span
                        className="w-2.5 h-2.5 rounded-full"
                        style={{ backgroundColor: CHART_COLORS[idx % CHART_COLORS.length] }}
                      />
                      <span className="text-slate-300">{a.asset_class}</span>
                    </div>
                    <span className="font-medium text-slate-100 tabular-nums">{a.allocation_pct}%</span>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <div className="flex-1 flex items-center justify-center text-xs text-slate-400">No active holdings</div>
          )}
        </div>
      </div>

      {/* Fund-wise Performance Table */}
      <div className="bg-slate-900/90 border border-slate-800 rounded-xl overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-800 flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold text-white">Fund-wise Performance &amp; Holdings</h3>
            <p className="text-xs text-slate-400">FIFO cost basis, current AMFI NAV, unrealized P&amp;L, and XIRR</p>
          </div>
          <span className="text-xs text-slate-400">{activeHoldings.length} Active Holding(s)</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-950/70 text-slate-400 uppercase tracking-wider">
              <tr>
                <th className="px-4 py-3">Scheme</th>
                <th className="px-4 py-3 text-right">Units</th>
                <th className="px-4 py-3 text-right">Avg Cost</th>
                <th className="px-4 py-3 text-right">Latest NAV</th>
                <th className="px-4 py-3 text-right">Value</th>
                <th className="px-4 py-3 text-right">Unrealized P&amp;L</th>
                <th className="px-4 py-3 text-right">XIRR</th>
                <th className="px-4 py-3 text-right">Alloc</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80">
              {summary.holdings.map((h) => (
                <tr key={h.scheme_code} className="hover:bg-slate-800/40 transition-colors">
                  <td className="px-4 py-3">
                    <div className="font-medium text-slate-100">{h.scheme_name}</div>
                    <div className="text-[11px] text-slate-400 mt-0.5">
                      #{h.scheme_code} · {h.scheme_category || 'N/A'} · {h.plan || 'Plan N/A'}
                    </div>
                  </td>
                  <td className="px-4 py-3 text-right tabular-nums text-slate-200">{h.units_held.toFixed(3)}</td>
                  <td className="px-4 py-3 text-right tabular-nums text-slate-300">
                    {h.average_cost_per_unit ? `₹${h.average_cost_per_unit.toFixed(2)}` : '—'}
                  </td>
                  <td className="px-4 py-3 text-right tabular-nums">
                    <div className="text-slate-200">{h.current_nav ? `₹${h.current_nav.toFixed(4)}` : 'Missing'}</div>
                    <div className="text-[10px] text-slate-500">
                      {h.nav_date || 'No NAV'} {h.is_stale_nav ? '(Stale)' : ''}
                    </div>
                  </td>
                  <td className="px-4 py-3 text-right tabular-nums font-medium text-white">
                    {h.current_value !== null ? formatINR(h.current_value) : 'Missing NAV'}
                  </td>
                  <td
                    className={`px-4 py-3 text-right tabular-nums font-medium ${
                      (h.unrealized_pnl || 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                    }`}
                  >
                    {h.unrealized_pnl !== null ? formatINR(h.unrealized_pnl) : '—'}
                  </td>
                  <td
                    className={`px-4 py-3 text-right tabular-nums ${
                      (h.xirr_pct || 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                    }`}
                  >
                    {formatPct(h.xirr_pct, true)}
                  </td>
                  <td className="px-4 py-3 text-right tabular-nums text-slate-300">{h.allocation_pct}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Multi-portfolio breakdown */}
      {overview?.portfolios?.length > 1 && (
        <div className="bg-slate-900/90 border border-slate-800 rounded-xl p-5">
          <h3 className="text-sm font-semibold text-white mb-3">All Portfolios Allocation</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {overview.portfolios.map((p) => (
              <div key={p.portfolio_id} className="bg-slate-950/70 border border-slate-800 rounded-lg p-3.5">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium text-white">{p.portfolio_name}</span>
                  <span className="text-xs font-semibold text-emerald-400 tabular-nums">{p.allocation_pct}%</span>
                </div>
                <div className="mt-1.5 text-xs text-slate-400 tabular-nums">
                  Value: {p.current_market_value !== null ? formatINR(p.current_market_value) : 'Incomplete'} · XIRR:{' '}
                  {formatPct(p.xirr_pct, true)}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
