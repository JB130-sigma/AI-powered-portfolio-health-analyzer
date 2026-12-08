from datetime import date
import json
import requests

from app.analytics.risk import compute_portfolio_risk_analytics
from app.health.scorer import compute_portfolio_health
from app.portfolio.engine import compute_portfolio_valuation
from config import OLLAMA_BASE_URL, OLLAMA_MODEL

FINANCIAL_DISCLAIMER = (
    "Disclaimer: This analysis is strictly educational and based on historical NAV data and "
    "user-recorded transactions. It does not constitute regulated investment advice, and "
    "historical returns do not guarantee future performance. Consult a SEBI-registered "
    "investment adviser before making investment decisions."
)


def check_ollama_status() -> dict:
    try:
        resp = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=2)
        resp.raise_for_status()
        models = [m.get("name") for m in resp.json().get("models", [])]
        return {
            "available": True,
            "base_url": OLLAMA_BASE_URL,
            "configured_model": OLLAMA_MODEL,
            "model_installed": OLLAMA_MODEL in models,
            "installed_models": models,
        }
    except Exception as exc:
        return {
            "available": False,
            "base_url": OLLAMA_BASE_URL,
            "configured_model": OLLAMA_MODEL,
            "model_installed": False,
            "error": str(exc),
        }


def build_grounded_context(portfolio_id: int, user_id: int, as_of_date: date | None = None) -> dict:
    valuation = compute_portfolio_valuation(portfolio_id, user_id, as_of_date=as_of_date)
    risk = compute_portfolio_risk_analytics(portfolio_id, user_id, as_of_date=as_of_date)
    health = compute_portfolio_health(portfolio_id, user_id, as_of_date=as_of_date)

    # Compact, strictly factual structured payload for LLM grounding
    return {
        "portfolio_name": valuation["portfolio"]["name"],
        "as_of_date": valuation["as_of_date"],
        "has_transactions": valuation["has_transactions"],
        "data_quality": {
            "has_incomplete_valuation": valuation["has_incomplete_valuation"],
            "has_stale_nav": valuation["has_stale_nav"],
            "risk_sufficient_data": risk.get("has_sufficient_data", False),
            "health_sufficiency_notes": health.get("data_sufficiency", {}).get("notes", []),
            "sector_data_available": risk.get("sector_concentration", {}).get("available", False),
        },
        "valuation_summary": {
            "total_invested_gross": valuation["total_invested_gross"],
            "cost_basis_remaining": valuation["cost_basis_remaining"],
            "current_market_value": valuation["current_market_value"],
            "unrealized_pnl": valuation["unrealized_pnl"],
            "realized_pnl": valuation["realized_pnl"],
            "total_dividends": valuation["total_dividends"],
            "absolute_return_pct": valuation["absolute_return_pct"],
            "cagr_pct": valuation["cagr_pct"],
            "xirr_pct": valuation["xirr_pct"],
            "holdings_count": valuation["holdings_count"],
        },
        "holdings": [
            {
                "scheme_name": h["scheme_name"],
                "category": h["scheme_category"],
                "plan": h["plan"],
                "allocation_pct": h["allocation_pct"],
                "cost_basis_remaining": h["cost_basis_remaining"],
                "current_value": h["current_value"],
                "xirr_pct": h["xirr_pct"],
                "valuation_status": h["valuation_status"],
            }
            for h in valuation["holdings"][:15]
        ],
        "risk_metrics": {
            "assumptions": risk.get("assumptions"),
            "volatility_and_sharpe": risk.get("volatility_and_sharpe"),
            "drawdown": risk.get("drawdown"),
            "benchmark_comparison": risk.get("benchmark_comparison"),
            "asset_allocation": risk.get("asset_allocation"),
            "concentration": {
                "top_1_scheme_pct": risk.get("concentration", {}).get("top_1_scheme_pct"),
                "top_3_schemes_pct": risk.get("concentration", {}).get("top_3_schemes_pct"),
                "hhi_index": risk.get("concentration", {}).get("hhi_index"),
                "effective_number_of_funds": risk.get("concentration", {}).get("effective_number_of_funds"),
                "top_amc_pct": risk.get("concentration", {}).get("top_amc_pct"),
            },
        },
        "health_score": {
            "overall_score": health.get("overall_score"),
            "grade": health.get("grade"),
            "health_label": health.get("health_label"),
            "risk_classification": health.get("risk_classification"),
            "factor_breakdown": health.get("factor_breakdown"),
            "strengths": health.get("strengths"),
            "weaknesses": health.get("weaknesses"),
            "attention_required": health.get("attention_required"),
        },
    }


def _build_deterministic_fallback_response(ctx: dict, question: str | None = None) -> str:
    val = ctx["valuation_summary"]
    health = ctx["health_score"]
    risk = ctx["risk_metrics"]
    dq = ctx["data_quality"]

    if not ctx["has_transactions"]:
        return (
            f"Portfolio '{ctx['portfolio_name']}' currently has no recorded transactions. "
            "Add mutual fund purchases or SIP transactions to compute valuation, risk metrics, "
            f"and health scores.\n\n{FINANCIAL_DISCLAIMER}"
        )

    lines = [
        f"### Portfolio Analysis Summary — {ctx['portfolio_name']} (as of {ctx['as_of_date']})",
        "",
        "**1. Performance & Valuation (Actual Calculated Data):**",
        f"- Gross Invested: INR {val['total_invested_gross']:,.2f} | Remaining Cost Basis: INR {val['cost_basis_remaining']:,.2f}",
        (
            f"- Current Value: INR {val['current_market_value']:,.2f} | Unrealized P&L: INR {val['unrealized_pnl']:,.2f}"
            if val["current_market_value"] is not None
            else "- Current Value: Incomplete (one or more holdings have MISSING_NAV)"
        ),
        f"- Realized P&L: INR {val['realized_pnl']:,.2f} | XIRR: {val['xirr_pct']}%"
        if val["xirr_pct"] is not None
        else f"- Realized P&L: INR {val['realized_pnl']:,.2f} | XIRR: Unavailable / Insufficient data",
        "",
        f"**2. Portfolio Health Score:** {health['overall_score']}/100 (Grade {health['grade']} — {health['health_label']}, Risk: {health['risk_classification']})",
    ]

    if health["strengths"]:
        lines.append("- Strengths: " + "; ".join(health["strengths"]))
    if health["weaknesses"]:
        lines.append("- Weaknesses: " + "; ".join(health["weaknesses"]))

    vol = risk.get("volatility_and_sharpe") or {}
    dd = risk.get("drawdown") or {}
    conc = risk.get("concentration") or {}
    lines.extend(
        [
            "",
            "**3. Risk & Diversification (Assumptions: 6.50% risk-free rate, cadence-adjusted annualization):**",
            f"- Active Schemes: {val['holdings_count']} | Effective Funds (HHI): {conc.get('effective_number_of_funds')} | Top Holding Weight: {conc.get('top_1_scheme_pct')}%",
            (
                f"- Annualized Volatility: {vol.get('annualized_volatility_pct')}% | Sharpe Ratio: {vol.get('sharpe_ratio')} | Max Drawdown: {dd.get('max_drawdown_pct')}%"
                if vol.get("sufficient_data")
                else f"- Volatility & Sharpe: Not calculated (only {vol.get('observations', 0)} return observations available)."
            ),
        ]
    )

    if dq["has_incomplete_valuation"] or dq["has_stale_nav"] or dq["health_sufficiency_notes"]:
        notes = list(dq["health_sufficiency_notes"])
        if dq["has_stale_nav"]:
            notes.append("Carry-forward stale NAV (>7 days old) used for one or more funds.")
        lines.append("")
        lines.append("**4. Data Limitations Identified:** " + " ".join(notes))

    if question:
        lines.extend(
            [
                "",
                f"**Regarding your question** (*\"{question}\"*): Based strictly on the calculated figures above, "
                "review the factor breakdown and risk metrics listed above. (Note: Local Ollama LLM service was "
                "unreachable, so this grounded analytical summary was generated deterministically from Portfolio Engine data.)",
            ]
        )

    lines.extend(["", FINANCIAL_DISCLAIMER])
    return "\n".join(lines)


def ask_portfolio_advisor(
    portfolio_id: int,
    user_id: int,
    question: str,
    history: list[dict] | None = None,
    as_of_date: date | None = None,
) -> dict:
    ctx = build_grounded_context(portfolio_id, user_id, as_of_date=as_of_date)

    system_prompt = (
        "You are an AI Mutual Fund Portfolio Analyst. Follow these STRICT rules:\n"
        "1. Use ONLY the structured JSON portfolio metrics provided below. NEVER invent or recalculate numbers.\n"
        "2. Explicitly distinguish actual calculated data from model assumptions (e.g. 6.50% risk-free rate, carry-forward NAVs, benchmark proxy).\n"
        "3. Explicitly call out any insufficient, missing, or stale data flags in data_quality.\n"
        "4. NEVER guarantee future investment returns.\n"
        "5. NEVER give unsupported buy/sell recommendations for specific securities.\n"
        "6. End every response with a brief financial disclaimer.\n\n"
        f"STRUCTURED_PORTFOLIO_CONTEXT:\n{json.dumps(ctx, indent=2)}"
    )

    messages = [{"role": "system", "content": system_prompt}]
    if history:
        for msg in history[-6:]:
            if msg.get("role") in ("user", "assistant") and msg.get("content"):
                messages.append({"role": msg["role"], "content": str(msg["content"])[:2000]})
    messages.append({"role": "user", "content": question})

    try:
        resp = requests.post(
            f"{OLLAMA_BASE_URL}/api/chat",
            json={
                "model": OLLAMA_MODEL,
                "messages": messages,
                "stream": False,
                "options": {"temperature": 0.2},
            },
            timeout=45,
        )
        resp.raise_for_status()
        answer = resp.json().get("message", {}).get("content", "").strip()
        if not answer:
            raise ValueError("Empty response from Ollama")
        if "disclaimer" not in answer.lower():
            answer = f"{answer}\n\n{FINANCIAL_DISCLAIMER}"
        return {
            "source": "ollama",
            "model": OLLAMA_MODEL,
            "answer": answer,
            "data_quality": ctx["data_quality"],
            "disclaimer": FINANCIAL_DISCLAIMER,
        }
    except Exception as exc:
        return {
            "source": "deterministic_fallback",
            "model": None,
            "fallback_reason": f"Ollama unavailable ({exc})",
            "answer": _build_deterministic_fallback_response(ctx, question=question),
            "data_quality": ctx["data_quality"],
            "disclaimer": FINANCIAL_DISCLAIMER,
        }


def generate_portfolio_insights(
    portfolio_id: int,
    user_id: int,
    as_of_date: date | None = None,
) -> dict:
    return ask_portfolio_advisor(
        portfolio_id=portfolio_id,
        user_id=user_id,
        question=(
            "Provide a clear, structured executive summary of this portfolio's performance, "
            "risk metrics, concentration risks, asset allocation, and why it received its health score."
        ),
        as_of_date=as_of_date,
    )
