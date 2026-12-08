import { AlertTriangle, CheckCircle2, Info, ShieldAlert } from 'lucide-react';
import { EmptyState, MetricCard, formatPct } from './UiPrimitives';

export default function RiskHealthTab({ risk, health }) {
  if (!risk || !health || health.health_label === 'INSUFFICIENT_DATA') {
    return (
      <EmptyState
        icon={ShieldAlert}
        title="Risk & Health Analytics Unavailable"
        description="Add active mutual fund holdings to evaluate volatility, drawdown, Sharpe ratio, concentration, and portfolio health."
      />
    );
  }

  const vol = risk.volatility_and_sharpe || {};
  const dd = risk.drawdown || {};
  const conc = risk.concentration || {};
  const bm = risk.benchmark_comparison || {};
  const exp = risk.explanations || {};

  const scoreColor =
    health.overall_score >= 80
      ? 'text-emerald-400'
      : health.overall_score >= 65
        ? 'text-cyan-400'
        : health.overall_score >= 50
          ? 'text-amber-400'
          : 'text-rose-400';

  return (
    <div className="space-y-6">
      {/* Health Score Banner */}
      <div className="bg-slate-900/90 border border-slate-800 rounded-xl p-6 grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="flex flex-col justify-center border-b lg:border-b-0 lg:border-r border-slate-800 pb-4 lg:pb-0 lg:pr-6">
          <div className="text-xs uppercase tracking-wider text-slate-400">Explainable Portfolio Health Score</div>
          <div className="flex items-baseline gap-3 mt-2">
            <span className={`text-5xl font-bold tabular-nums ${scoreColor}`}>{health.overall_score}</span>
            <span className="text-lg text-slate-400">/ 100</span>
            <span className="ml-auto px-3 py-1 rounded-full bg-slate-800 text-xs font-semibold text-white">
              Grade {health.grade} · {health.health_label}
            </span>
          </div>
          <div className="mt-3 text-xs text-slate-300">
            Risk Classification: <span className="font-semibold text-white">{health.risk_classification}</span> (Target Profile:{' '}
            {health.user_risk_profile})
          </div>
          {!health.data_sufficiency?.is_sufficient && (
            <div className="mt-3 text-xs text-amber-300 bg-amber-950/50 border border-amber-800/70 rounded-lg p-2.5">
              {health.data_sufficiency.notes.join(' ')}
            </div>
          )}
        </div>

        <div className="lg:col-span-2 space-y-3">
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Score Factor Breakdown</h4>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {health.factor_breakdown.map((f) => {
              const pct = (f.score / f.max_score) * 100;
              return (
                <div key={f.factor} className="bg-slate-950/70 border border-slate-800 rounded-lg p-3">
                  <div className="flex items-center justify-between text-xs font-medium">
                    <span className="text-slate-200">{f.factor}</span>
                    <span className="tabular-nums text-emerald-400">
                      {f.score} / {f.max_score}
                    </span>
                  </div>
                  <div className="w-full h-1.5 bg-slate-800 rounded-full mt-2 overflow-hidden">
                    <div className="h-full bg-emerald-500 rounded-full" style={{ width: `${pct}%` }} />
                  </div>
                  <p className="mt-1.5 text-[11px] text-slate-400">{f.explanation}</p>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Strengths / Weaknesses / Attention */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="bg-slate-900/90 border border-slate-800 rounded-xl p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-emerald-400 uppercase mb-2.5">
            <CheckCircle2 className="w-4 h-4" /> Strengths
          </div>
          <ul className="space-y-1.5 text-xs text-slate-300">
            {health.strengths.length ? (
              health.strengths.map((s, i) => <li key={i}>• {s}</li>)
            ) : (
              <li className="text-slate-500">No major strengths flagged yet.</li>
            )}
          </ul>
        </div>

        <div className="bg-slate-900/90 border border-slate-800 rounded-xl p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-rose-400 uppercase mb-2.5">
            <AlertTriangle className="w-4 h-4" /> Weaknesses
          </div>
          <ul className="space-y-1.5 text-xs text-slate-300">
            {health.weaknesses.length ? (
              health.weaknesses.map((w, i) => <li key={i}>• {w}</li>)
            ) : (
              <li className="text-slate-500">No major structural weaknesses detected.</li>
            )}
          </ul>
        </div>

        <div className="bg-slate-900/90 border border-slate-800 rounded-xl p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-amber-400 uppercase mb-2.5">
            <Info className="w-4 h-4" /> Areas Requiring Attention
          </div>
          <ul className="space-y-1.5 text-xs text-slate-300">
            {health.attention_required.length ? (
              health.attention_required.map((a, i) => <li key={i}>• {a}</li>)
            ) : (
              <li className="text-slate-500">No immediate action flags.</li>
            )}
          </ul>
        </div>
      </div>

      {/* Risk KPIs */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          label="Annualized Volatility"
          value={vol.sufficient_data ? formatPct(vol.annualized_volatility_pct) : 'Insufficient Data'}
          subtext={`Observations: ${vol.observations || 0} (min ${vol.required_observations || 10})`}
          tooltip={exp.annualized_volatility_pct}
        />
        <MetricCard
          label="Sharpe Ratio"
          value={vol.sufficient_data && vol.sharpe_ratio !== null ? vol.sharpe_ratio : 'Insufficient Data'}
          subtext={`Risk-free rate: ${risk.assumptions?.risk_free_rate_annual_pct}% p.a.`}
          tooltip={exp.sharpe_ratio}
        />
        <MetricCard
          label="Maximum Drawdown"
          value={dd.max_drawdown_pct !== undefined ? `-${dd.max_drawdown_pct}%` : 'N/A'}
          subtext={dd.peak_date ? `${dd.peak_date} → ${dd.trough_date}` : 'Need >= 2 NAV dates'}
          tone="negative"
          tooltip={exp.max_drawdown_pct}
        />
        <MetricCard
          label="HHI Concentration"
          value={conc.hhi_index ?? '—'}
          subtext={`Effective funds: ${conc.effective_number_of_funds ?? '—'} · Top 1: ${conc.top_1_scheme_pct ?? 0}%`}
          tooltip={exp.hhi_concentration}
        />
      </div>

      {/* Benchmark Comparison & Rolling Returns */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-slate-900/90 border border-slate-800 rounded-xl p-5">
          <h3 className="text-sm font-semibold text-white mb-1">Benchmark Comparison</h3>
          <p className="text-xs text-slate-400 mb-4">
            {bm.available ? `${bm.benchmark.name} (${bm.window_start} → ${bm.window_end})` : bm.reason}
          </p>
          {bm.available && (
            <div className="grid grid-cols-2 gap-3 text-xs">
              <div className="bg-slate-950/70 border border-slate-800 rounded-lg p-3">
                <div className="text-slate-400">Portfolio TWR Return</div>
                <div className="text-base font-semibold text-white mt-1 tabular-nums">{formatPct(bm.portfolio_twr_return_pct, true)}</div>
              </div>
              <div className="bg-slate-950/70 border border-slate-800 rounded-lg p-3">
                <div className="text-slate-400">Benchmark Return</div>
                <div className="text-base font-semibold text-white mt-1 tabular-nums">{formatPct(bm.benchmark_return_pct, true)}</div>
              </div>
              <div className="bg-slate-950/70 border border-slate-800 rounded-lg p-3">
                <div className="text-slate-400">Excess Return</div>
                <div className={`text-base font-semibold mt-1 tabular-nums ${bm.excess_return_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                  {formatPct(bm.excess_return_pct, true)}
                </div>
              </div>
              <div className="bg-slate-950/70 border border-slate-800 rounded-lg p-3">
                <div className="text-slate-400">Beta / Correlation</div>
                <div className="text-base font-semibold text-white mt-1 tabular-nums">
                  {bm.beta !== null ? `${bm.beta} / ${bm.correlation}` : 'Need >= 10 overlap pts'}
                </div>
              </div>
            </div>
          )}
        </div>

        <div className="bg-slate-900/90 border border-slate-800 rounded-xl p-5">
          <h3 className="text-sm font-semibold text-white mb-1">Rolling Returns &amp; Data Scope</h3>
          <p className="text-xs text-slate-400 mb-4">Calculated only when historical date span meets window requirements</p>
          <div className="space-y-2 text-xs">
            {Object.entries(risk.rolling_returns || {}).map(([key, item]) => (
              <div key={key} className="flex items-center justify-between bg-slate-950/70 border border-slate-800 rounded-lg px-3 py-2">
                <span className="font-medium text-slate-200">{key.toUpperCase()} Rolling</span>
                {item.available ? (
                  <span className="tabular-nums text-slate-300">
                    Min {formatPct(item.min_pct, true)} · Avg {formatPct(item.avg_pct, true)} · Max {formatPct(item.max_pct, true)}
                  </span>
                ) : (
                  <span className="text-slate-500">{item.reason}</span>
                )}
              </div>
            ))}
          </div>
          <p className="mt-3 text-[11px] text-slate-400">
            Sector Concentration: {risk.sector_concentration?.reason}
          </p>
        </div>
      </div>

      <p className="text-[11px] text-slate-500">{health.disclaimer}</p>
    </div>
  );
}
