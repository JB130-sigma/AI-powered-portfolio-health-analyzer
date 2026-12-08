from datetime import date

from app.analytics.risk import compute_portfolio_risk_analytics
from app.database.connection import get_connection
from app.portfolio.engine import compute_portfolio_valuation


def _get_user_risk_profile(user_id: int) -> str:
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("SELECT risk_profile FROM users WHERE id = %s;", (user_id,))
        row = cur.fetchone()
        return row[0] if row else "MODERATE"
    finally:
        cur.close()
        conn.close()


def score_portfolio_health_from_data(
    valuation: dict,
    risk: dict,
    user_risk_profile: str = "MODERATE",
) -> dict:
    """
    Transparent, explainable Portfolio Health Scoring Engine (0 - 100).

    Explicitly avoids equating raw historical returns with portfolio health:
    a high-return portfolio with severe concentration or excessive volatility
    will be penalized accordingly.
    """
    if not valuation.get("has_transactions") or valuation.get("holdings_count", 0) == 0:
        return {
            "portfolio_id": valuation["portfolio"]["id"],
            "overall_score": None,
            "grade": None,
            "health_label": "INSUFFICIENT_DATA",
            "risk_classification": "Unknown",
            "user_risk_profile": user_risk_profile,
            "data_sufficiency": {
                "is_sufficient": False,
                "notes": ["Portfolio has no active holdings. Add transactions to compute health score."],
            },
            "factor_breakdown": [],
            "strengths": [],
            "weaknesses": [],
            "attention_required": ["Add mutual fund holdings to generate a portfolio health score."],
            "methodology_notes": [
                "Health score requires at least one active holding with valid valuation.",
            ],
            "disclaimer": (
                "Portfolio health scores reflect historical diversification, risk, and cost "
                "metrics and do not guarantee future investment returns."
            ),
        }

    strengths: list[str] = []
    weaknesses: list[str] = []
    attention: list[str] = []
    sufficiency_notes: list[str] = []

    if valuation.get("has_incomplete_valuation"):
        sufficiency_notes.append("One or more holdings lack NAV history (MISSING_NAV).")
        attention.append("Verify scheme codes with missing NAV data before making allocation decisions.")
    if valuation.get("has_stale_nav"):
        sufficiency_notes.append("One or more holdings rely on carry-forward NAVs older than 7 days.")
        attention.append("Refresh daily NAV ETL pipeline so all holdings reflect current market NAVs.")

    conc = risk.get("concentration", {})
    active_count = conc.get("active_schemes_count", 0)
    eff_funds = conc.get("effective_number_of_funds", 0.0)
    top1_pct = conc.get("top_1_scheme_pct", 100.0)
    top_amc_pct = conc.get("top_amc_pct", 100.0)
    hhi = conc.get("hhi_index", 10000.0)

    # 1. Diversification & Effective Funds (20 pts)
    if eff_funds >= 4.0 and active_count <= 12:
        div_score = 20.0
        div_status = "GOOD"
        strengths.append(f"Well-diversified across {active_count} active schemes (effective funds: {eff_funds}).")
    elif eff_funds >= 2.5 and active_count <= 15:
        div_score = 14.0
        div_status = "MODERATE"
    elif active_count > 15:
        div_score = 12.0
        div_status = "OVER_DIVERSIFIED"
        weaknesses.append(f"Portfolio holds {active_count} schemes, increasing overlap and monitoring clutter.")
        attention.append("Review whether overlapping schemes can be consolidated.")
    else:
        div_score = 6.0 if active_count > 1 else 3.0
        div_status = "WEAK"
        weaknesses.append(f"Low diversification: effective number of funds is {eff_funds} across {active_count} scheme(s).")
        attention.append("Consider spreading capital across distinct fund categories rather than 1-2 schemes.")

    # 2. Concentration Risk (20 pts)
    if top1_pct <= 25.0 and top_amc_pct <= 35.0:
        conc_score = 20.0
        conc_status = "GOOD"
        strengths.append(f"Controlled concentration: largest fund is {top1_pct}% and top AMC is {top_amc_pct}%.")
    elif top1_pct <= 40.0 and top_amc_pct <= 55.0:
        conc_score = 13.0
        conc_status = "MODERATE"
    else:
        conc_score = 5.0
        conc_status = "HIGH_CONCENTRATION"
        weaknesses.append(
            f"High concentration risk: top scheme represents {top1_pct}% (HHI: {hhi}), top AMC {top_amc_pct}%."
        )
        attention.append("Single-scheme or single-AMC exposure exceeds prudent diversification thresholds.")

    # 3. Volatility & Drawdown Control (20 pts)
    vol_info = risk.get("volatility_and_sharpe", {})
    dd_info = risk.get("drawdown") or {}
    ann_vol = vol_info.get("annualized_volatility_pct")
    max_dd = dd_info.get("max_drawdown_pct")

    vol_thresholds = {
        "CONSERVATIVE": (8.0, 14.0),
        "MODERATE": (15.0, 22.0),
        "AGGRESSIVE": (22.0, 30.0),
    }
    low_v, high_v = vol_thresholds.get(user_risk_profile, (15.0, 22.0))

    if not vol_info.get("sufficient_data") or ann_vol is None:
        vol_score = 10.0  # neutral when history is short
        vol_status = "INSUFFICIENT_HISTORY"
        sufficiency_notes.append(
            f"Only {vol_info.get('observations', 0)} return observations available "
            f"(minimum {vol_info.get('required_observations', 10)} required for full volatility scoring)."
        )
    else:
        if ann_vol <= low_v and (max_dd is None or max_dd <= 12.0):
            vol_score = 20.0
            vol_status = "GOOD"
            strengths.append(
                f"Volatility ({ann_vol}% p.a.) and max drawdown ({max_dd}%) align well with {user_risk_profile} profile."
            )
        elif ann_vol <= high_v and (max_dd is None or max_dd <= 22.0):
            vol_score = 14.0
            vol_status = "MODERATE"
        else:
            vol_score = 6.0
            vol_status = "ELEVATED_RISK"
            weaknesses.append(
                f"Elevated volatility ({ann_vol}% p.a.) or drawdown ({max_dd}%) for {user_risk_profile} profile."
            )
            attention.append("Review high-beta equity/thematic weights if downside protection is important.")

    # 4. Risk-Adjusted Returns (Sharpe & Benchmark Efficiency) (15 pts)
    sharpe = vol_info.get("sharpe_ratio")
    bm_comp = risk.get("benchmark_comparison", {})
    if not vol_info.get("sufficient_data") or sharpe is None:
        perf_score = 7.5
        perf_status = "INSUFFICIENT_HISTORY"
    else:
        if sharpe >= 1.0:
            perf_score = 15.0
            perf_status = "GOOD"
            strengths.append(f"Strong risk-adjusted return (Sharpe ratio {sharpe}).")
        elif sharpe >= 0.4:
            perf_score = 11.0
            perf_status = "MODERATE"
        elif sharpe >= 0.0:
            perf_score = 7.0
            perf_status = "WEAK"
            weaknesses.append(f"Sub-optimal risk-adjusted return (Sharpe ratio {sharpe}).")
        else:
            perf_score = 4.0
            perf_status = "NEGATIVE_SHARPE"
            weaknesses.append(f"Negative Sharpe ratio ({sharpe}): returns lag the risk-free benchmark.")

        if bm_comp.get("available") and bm_comp.get("excess_return_pct") is not None:
            ex = bm_comp["excess_return_pct"]
            if ex < -3.0:
                weaknesses.append(
                    f"Portfolio trailed benchmark ({bm_comp['benchmark']['code']}) by {abs(ex)}% over the observed window."
                )

    # 5. Asset Allocation Alignment (15 pts)
    asset_map = {a["asset_class"]: a["allocation_pct"] for a in risk.get("asset_allocation", [])}
    eq_pct = asset_map.get("Equity", 0.0)
    debt_pct = asset_map.get("Debt", 0.0)
    hyb_pct = asset_map.get("Hybrid", 0.0) + asset_map.get("Hybrid / Solution", 0.0)
    effective_eq = eq_pct + 0.65 * hyb_pct

    target_ranges = {
        "CONSERVATIVE": (10.0, 45.0),
        "MODERATE": (40.0, 75.0),
        "AGGRESSIVE": (65.0, 95.0),
    }
    t_min, t_max = target_ranges.get(user_risk_profile, (40.0, 75.0))
    if t_min <= effective_eq <= t_max:
        alloc_score = 15.0
        alloc_status = "ALIGNED"
        strengths.append(
            f"Asset mix (Equity {eq_pct}%, Hybrid {round(hyb_pct, 1)}%, Debt {debt_pct}%) aligns with {user_risk_profile} risk profile."
        )
    elif abs(effective_eq - t_min) <= 15.0 or abs(effective_eq - t_max) <= 15.0:
        alloc_score = 10.0
        alloc_status = "SLIGHT_DRIFT"
    else:
        alloc_score = 5.0
        alloc_status = "MISALIGNED"
        weaknesses.append(
            f"Asset allocation (effective equity ~{round(effective_eq, 1)}%) diverges from {user_risk_profile} target range ({t_min}%–{t_max}%)."
        )
        attention.append("Review equity vs debt balance relative to your risk tolerance.")

    # 6. Investment Consistency & Cost Discipline (10 pts)
    active_holdings = [h for h in valuation["holdings"] if h["units_held"] > 0]
    sip_holdings = sum(1 for h in active_holdings if h.get("sip_count", 0) > 0)
    regular_holdings = [h for h in active_holdings if (h.get("plan") or "").lower().startswith("regular")]

    cons_score = 4.0  # base for active investing
    if sip_holdings > 0:
        cons_score += 3.0
        strengths.append(f"Systematic SIP discipline observed across {sip_holdings} holding(s).")
    else:
        attention.append("No SIP transactions recorded; periodic investing helps reduce market-timing risk.")

    if not regular_holdings:
        cons_score += 3.0
        strengths.append("Zero Regular-plan holdings detected (cost-efficient Direct plans).")
    else:
        weaknesses.append(
            f"{len(regular_holdings)} active holding(s) appear to be Regular plans with higher embedded expense ratios."
        )
        attention.append("Evaluate Direct plan expense impact versus Regular plans if advisor-free.")

    cons_status = "GOOD" if cons_score >= 8.0 else "MODERATE"

    overall_score = round(div_score + conc_score + vol_score + perf_score + alloc_score + cons_score, 1)

    if overall_score >= 80:
        grade, health_label = "A", "Healthy"
    elif overall_score >= 65:
        grade, health_label = "B", "Good"
    elif overall_score >= 50:
        grade, health_label = "C", "Needs Attention"
    else:
        grade, health_label = "D", "At Risk"

    if effective_eq >= 75 or (ann_vol is not None and ann_vol >= 20):
        risk_classification = "High"
    elif effective_eq >= 50 or (ann_vol is not None and ann_vol >= 12):
        risk_classification = "Moderately High"
    elif effective_eq >= 25:
        risk_classification = "Moderate"
    else:
        risk_classification = "Low"

    factor_breakdown = [
        {
            "factor": "Diversification & Fund Count",
            "score": div_score,
            "max_score": 20.0,
            "weight_pct": 20,
            "status": div_status,
            "explanation": f"{active_count} active schemes with {eff_funds} effective funds (HHI-adjusted).",
        },
        {
            "factor": "Concentration Risk Control",
            "score": conc_score,
            "max_score": 20.0,
            "weight_pct": 20,
            "status": conc_status,
            "explanation": f"Largest scheme weight: {top1_pct}%; largest AMC weight: {top_amc_pct}%.",
        },
        {
            "factor": "Volatility & Drawdown Control",
            "score": vol_score,
            "max_score": 20.0,
            "weight_pct": 20,
            "status": vol_status,
            "explanation": (
                f"Annualized volatility: {ann_vol}%, Max drawdown: {max_dd}%."
                if ann_vol is not None
                else "Neutral score applied due to insufficient return history."
            ),
        },
        {
            "factor": "Risk-Adjusted Performance (Sharpe)",
            "score": perf_score,
            "max_score": 15.0,
            "weight_pct": 15,
            "status": perf_status,
            "explanation": (
                f"Sharpe ratio: {sharpe}."
                if sharpe is not None
                else "Neutral score applied due to insufficient return history."
            ),
        },
        {
            "factor": "Asset Allocation Alignment",
            "score": alloc_score,
            "max_score": 15.0,
            "weight_pct": 15,
            "status": alloc_status,
            "explanation": f"Effective equity exposure ~{round(effective_eq, 1)}% vs {user_risk_profile} profile.",
        },
        {
            "factor": "Investment Consistency & Cost Discipline",
            "score": cons_score,
            "max_score": 10.0,
            "weight_pct": 10,
            "status": cons_status,
            "explanation": f"{sip_holdings} SIP scheme(s); {len(regular_holdings)} Regular-plan scheme(s).",
        },
    ]

    return {
        "portfolio_id": valuation["portfolio"]["id"],
        "overall_score": overall_score,
        "max_score": 100.0,
        "grade": grade,
        "health_label": health_label,
        "risk_classification": risk_classification,
        "user_risk_profile": user_risk_profile,
        "data_sufficiency": {
            "is_sufficient": len(sufficiency_notes) == 0,
            "notes": sufficiency_notes,
        },
        "factor_breakdown": factor_breakdown,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "attention_required": attention,
        "methodology_notes": [
            "Weighted model: Diversification (20%), Concentration (20%), Volatility/Drawdown (20%), Risk-Adjusted Return (15%), Asset Allocation (15%), Consistency & Cost (10%).",
            "High historical returns never override concentration or excessive volatility penalties.",
            "Insufficient history receives neutral sub-scores and is explicitly flagged rather than penalized or inflated.",
        ],
        "disclaimer": (
            "Portfolio health scores reflect historical diversification, risk, and cost "
            "metrics and do not guarantee future investment returns."
        ),
    }


def compute_portfolio_health(
    portfolio_id: int,
    user_id: int,
    as_of_date: date | None = None,
) -> dict:
    valuation = compute_portfolio_valuation(portfolio_id, user_id, as_of_date=as_of_date)
    risk = compute_portfolio_risk_analytics(portfolio_id, user_id, as_of_date=as_of_date)
    profile = _get_user_risk_profile(user_id)
    return score_portfolio_health_from_data(valuation, risk, user_risk_profile=profile)
