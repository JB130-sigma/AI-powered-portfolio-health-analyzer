import { AlertTriangle, HelpCircle, Loader2 } from 'lucide-react';
import { useState } from 'react';

export function formatINR(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 2,
  }).format(Number(value));
}

export function formatPct(value, showSign = false) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return 'N/A';
  const num = Number(value);
  const sign = showSign && num > 0 ? '+' : '';
  return `${sign}${num.toFixed(2)}%`;
}

export function TooltipBadge({ text }) {
  const [open, setOpen] = useState(false);
  if (!text) return null;
  return (
    <span
      className="relative inline-flex items-center ml-1.5"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
    >
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-label="Metric explanation"
        className="text-slate-400 hover:text-emerald-400 transition-colors"
      >
        <HelpCircle className="w-3.5 h-3.5" />
      </button>
      {open && (
        <span className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 w-64 p-2.5 rounded-lg bg-slate-800 border border-slate-700 text-xs text-slate-200 shadow-xl z-50 leading-relaxed font-normal">
          {text}
        </span>
      )}
    </span>
  );
}

export function MetricCard({ label, value, subtext, tone = 'neutral', tooltip }) {
  const toneClass =
    tone === 'positive'
      ? 'text-emerald-400'
      : tone === 'negative'
        ? 'text-rose-400'
        : tone === 'warning'
          ? 'text-amber-400'
          : 'text-slate-100';

  return (
    <div className="bg-slate-900/90 border border-slate-800 rounded-xl p-4 flex flex-col justify-between">
      <div className="flex items-center text-xs font-medium text-slate-400 uppercase tracking-wider">
        <span>{label}</span>
        <TooltipBadge text={tooltip} />
      </div>
      <div className={`mt-2 text-2xl font-semibold tabular-nums ${toneClass}`}>{value}</div>
      {subtext && <div className="mt-1 text-xs text-slate-400">{subtext}</div>}
    </div>
  );
}

export function LoadingPanel({ message = 'Calculating portfolio analytics...' }) {
  return (
    <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-10 flex flex-col items-center justify-center text-slate-400">
      <Loader2 className="w-7 h-7 animate-spin text-emerald-400 mb-3" />
      <p className="text-sm">{message}</p>
    </div>
  );
}

export function EmptyState({ icon: Icon, title, description, action }) {
  return (
    <div className="bg-slate-900/60 border border-dashed border-slate-700 rounded-xl p-10 text-center flex flex-col items-center">
      {Icon && <Icon className="w-10 h-10 text-slate-500 mb-3" />}
      <h3 className="text-base font-semibold text-slate-200">{title}</h3>
      <p className="mt-1 text-sm text-slate-400 max-w-md">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorAlert({ message, onDismiss }) {
  if (!message) return null;
  return (
    <div className="bg-rose-950/60 border border-rose-800/80 text-rose-200 rounded-xl px-4 py-3 text-sm flex items-start justify-between gap-3">
      <div className="flex items-start gap-2.5">
        <AlertTriangle className="w-4 h-4 text-rose-400 mt-0.5 shrink-0" />
        <span>{message}</span>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          className="text-rose-300 hover:text-white text-xs underline shrink-0"
        >
          Dismiss
        </button>
      )}
    </div>
  );
}
