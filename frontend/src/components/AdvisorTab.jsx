import { useEffect, useState } from 'react';
import { Bot, Send, Sparkles } from 'lucide-react';
import { api } from '../api/client';
import { ErrorAlert } from './UiPrimitives';

const SAMPLE_PROMPTS = [
  'Why did my portfolio receive this health score?',
  'Explain my concentration risk and asset allocation.',
  'Are there any data gaps or stale NAVs in my portfolio?',
  'How did my portfolio perform compared to the benchmark?',
];

export default function AdvisorTab({ portfolioId }) {
  const [status, setStatus] = useState(null);
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    api.getAdvisorStatus().then(setStatus).catch(() => {});
  }, []);

  async function handleGenerateInsights() {
    setError('');
    setLoading(true);
    try {
      const res = await api.getAdvisorInsights(portfolioId);
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: res.answer,
          meta: res.source === 'ollama' ? `Ollama (${res.model})` : 'Deterministic Grounded Fallback',
        },
      ]);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleSend(promptText) {
    const q = (promptText ?? question).trim();
    if (!q || loading) return;
    setError('');
    setQuestion('');
    const nextHistory = [...messages, { role: 'user', content: q }];
    setMessages(nextHistory);
    setLoading(true);

    try {
      const res = await api.askAdvisor(portfolioId, {
        question: q,
        history: messages.map((m) => ({ role: m.role, content: m.content })),
      });
      setMessages([
        ...nextHistory,
        {
          role: 'assistant',
          content: res.answer,
          meta: res.source === 'ollama' ? `Ollama (${res.model})` : 'Deterministic Grounded Fallback',
        },
      ]);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-4">
      <ErrorAlert message={error} onDismiss={() => setError('')} />

      <div className="bg-slate-900/90 border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-lg bg-indigo-500/15 border border-indigo-500/30 flex items-center justify-center">
            <Bot className="w-5 h-5 text-indigo-400" />
          </div>
          <div>
            <h3 className="text-sm font-semibold text-white">Grounded AI Portfolio Advisor</h3>
            <p className="text-xs text-slate-400">
              Receives verified metrics from Portfolio Engine, Risk Analytics &amp; Health Scorer — never invents numbers.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2.5">
          {status && (
            <span
              className={`text-[11px] px-2.5 py-1 rounded-full border ${
                status.available && status.model_installed
                  ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                  : 'bg-amber-500/10 border-amber-500/30 text-amber-300'
              }`}
            >
              {status.available && status.model_installed
                ? `Ollama Ready (${status.configured_model})`
                : 'Ollama Offline (Grounded Fallback Active)'}
            </span>
          )}
          <button
            type="button"
            disabled={loading}
            onClick={handleGenerateInsights}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-indigo-500 hover:bg-indigo-400 disabled:opacity-60 text-white text-xs font-semibold cursor-pointer"
          >
            <Sparkles className="w-3.5 h-3.5" />
            Generate Insights
          </button>
        </div>
      </div>

      {/* Quick Prompts */}
      <div className="flex flex-wrap gap-2">
        {SAMPLE_PROMPTS.map((p) => (
          <button
            key={p}
            type="button"
            onClick={() => handleSend(p)}
            disabled={loading}
            className="text-xs px-3 py-1.5 rounded-full bg-slate-900 border border-slate-800 hover:border-indigo-500/50 text-slate-300 hover:text-white transition cursor-pointer"
          >
            {p}
          </button>
        ))}
      </div>

      {/* Chat Stream */}
      <div className="bg-slate-900/90 border border-slate-800 rounded-xl p-4 h-[420px] flex flex-col">
        <div className="flex-1 overflow-y-auto space-y-3 pr-1">
          {messages.length === 0 ? (
            <div className="h-full flex flex-col items-center justify-center text-center text-slate-400 text-xs px-4">
              <Bot className="w-9 h-9 text-slate-600 mb-2" />
              <p>Click &ldquo;Generate Insights&rdquo; or ask a question about your portfolio&rsquo;s returns, volatility, concentration, or health score.</p>
            </div>
          ) : (
            messages.map((m, i) => (
              <div
                key={i}
                className={`rounded-xl px-4 py-3 text-xs leading-relaxed whitespace-pre-wrap ${
                  m.role === 'user'
                    ? 'bg-emerald-500/15 border border-emerald-500/30 text-emerald-100 ml-10'
                    : 'bg-slate-950/80 border border-slate-800 text-slate-200 mr-10'
                }`}
              >
                {m.meta && <div className="text-[10px] uppercase tracking-wider text-indigo-400 mb-1">{m.meta}</div>}
                {m.content}
              </div>
            ))
          )}
          {loading && <div className="text-xs text-slate-400 animate-pulse">Analyzing calculated portfolio metrics...</div>}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleSend();
          }}
          className="mt-3 pt-3 border-t border-slate-800 flex gap-2"
        >
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask about XIRR, drawdown, concentration, or health score..."
            className="flex-1 px-3.5 py-2 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white focus:outline-none focus:border-indigo-500"
          />
          <button
            type="submit"
            disabled={loading || !question.trim()}
            className="inline-flex items-center gap-1.5 px-4 py-2 bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-slate-950 font-semibold rounded-lg text-sm cursor-pointer"
          >
            <Send className="w-4 h-4" />
            Ask
          </button>
        </form>
      </div>
    </div>
  );
}
