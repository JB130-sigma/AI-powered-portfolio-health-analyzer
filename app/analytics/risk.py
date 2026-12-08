from datetime import date, timedelta
from decimal import Decimal
import math

from app.database.connection import get_connection
from app.portfolio.engine import (
    FifoLot,
    _fetch_portfolio_transactions_and_navs,
    compute_portfolio_valuation,
)
from app.portfolio.service import get_owned_portfolio

RISK_FREE_RATE_ANNUAL_PCT = 6.5
TRADING_DAYS_PER_YEAR = 252
MIN_RETURN_OBSERVATIONS = 10

METRIC_EXPLANATIONS = {
    "annualized_volatility_pct": (
        "Annualized standard deviation of time-weighted returns, measuring how widely portfolio "
        "returns fluctuate around their average. Higher values indicate greater price swings."
    ),
    "sharpe_ratio": (
        "Excess annualized return above the risk-free rate (6.50% p.a.) divided by annualized "
        "volatility. Higher values indicate better return earned per unit of risk taken."
    ),
    "max_drawdown_pct": (
        "Largest peak-to-trough percentage drop in cumulative time-weighted portfolio value. "
        "Measures worst historical downside experienced before recovery."
    ),
    "rolling_returns": (
        "Returns measured across overlapping moving windows (e.g. 30D, 90D, 180D, 365D) to show "
        "consistency across market phases rather than single start/end dates."
    ),
    "hhi_concentration": (
        "Herfindahl-Hirschman Index (0 to 10,000) equals the sum of squared percentage weights. "
        "Below 1,500 indicates well-diversified holdings; above 2,500 indicates high concentration."
    ),
    "benchmark_beta": (
        "Sensitivity of portfolio returns to benchmark returns. Beta > 1 means wider swings than "
        "the benchmark; Beta < 1 means lower sensitivity."
    ),
}


def classify_asset_class(scheme_category: str | None, scheme_name: str | None = None) -> str:
    """Deterministically map AMFI scheme_category into Equity / Debt / Hybrid / Commodity / Other."""
    cat = (scheme_category or "").lower()
    name = (scheme_name or "").lower()

    if not cat:
        if "gold" in name or "silver" in name:
            return "Commodity"
        if "liquid" in name or "gilt" in name or "debt" in name or "bond" in name:
            return "Debt"
        return "Unclassified"

    if "gold" in cat or "silver" in cat:
        return "Commodity"
    if "hybrid" in cat or "balanced" in cat or "arbitrage" in cat or "multi asset" in cat or "equity savings" in cat:
        return "Hybrid"
    if "equity" in cat or "elss" in cat or cat == "growth" or "index funds - equity" in cat:
        return "Equity"
    if (
        "debt" in cat
        or "liquid" in cat
        or "gilt" in cat
        or "money market" in cat
        or "overnight" in cat
        or "income" in cat
        or "bond" in cat
        or "fixed term" in cat
        or "credit risk" in cat
        or "floater" in cat
        or "floating interest" in cat
    ):
        return "Debt"
    if "index" in cat or "etf" in cat:
        if "nifty" in name or "sensex" in name or "equity" in name or "midcap" in name or "smallcap" in name:
            return "Equity"
        return "Other"
    if "solution" in cat or "children" in cat or "retirement" in cat or "fof" in cat or "fund of funds" in cat or "life cycle" in cat:
        return "Hybrid / Solution"
    return "Other"


def _compute_twr_series(
    txs: list[dict],
    nav_rows: list[tuple[int, date, Decimal]],
    scheme_codes: list[int],
) -> list[dict]:
    """
    Build a time-weighted return (TWR) series free of external cash-flow distortion.
    Each point returns: {date, market_value, external_flow, period_return, days_elapsed, twr_index}.
    """
    if not txs or not nav_rows:
        return []

    nav_dates = sorted({r[1] for r in nav_rows})
    nav_lookup: dict[tuple[int, date], Decimal] = {(r[0], r[1]): Decimal(r[2]) for r in nav_rows}

    last_known_nav: dict[int, Decimal] = {}
    tx_idx = 0
    lots_by_scheme: dict[int, list[FifoLot]] = {}
    series: list[dict] = []

    for dt in nav_dates:
        external_flow = Decimal("0")
        while tx_idx < len(txs) and txs[tx_idx]["transaction_date"] <= dt:
            tx = txs[tx_idx]
            sc = tx["scheme_code"]
            sc_lots = lots_by_scheme.setdefault(sc, [])
            if tx["transaction_type"] in ("PURCHASE", "SIP"):
                total_cost = tx["amount"] + tx["charges"]
                sc_lots.append(
                    FifoLot(
                        acquisition_date=tx["transaction_date"],
                        remaining_units=tx["units"],
                        cost_per_unit=total_cost / tx["units"],
                    )
                )
                external_flow += total_cost
            elif tx["transaction_type"] == "REDEMPTION":
                rem = tx["units"]
                for lot in sc_lots:
                    if rem <= 0:
                        break
                    consume = min(lot.remaining_units, rem)
                    lot.remaining_units -= consume
                    rem -= consume
                lots_by_scheme[sc] = [l for l in sc_lots if l.remaining_units > Decimal("0.000001")]
                external_flow -= tx["amount"] - tx["charges"]
            elif tx["transaction_type"] == "DIVIDEND":
                external_flow -= tx["amount"]
            tx_idx += 1

        for sc in scheme_codes:
            if (sc, dt) in nav_lookup:
                last_known_nav[sc] = nav_lookup[(sc, dt)]

        market_val = Decimal("0")
        has_units = False
        missing_any = False
        for sc, sc_lots in lots_by_scheme.items():
            units = sum((l.remaining_units for l in sc_lots), Decimal("0"))
            if units <= Decimal("0.000001"):
                continue
            has_units = True
            if sc in last_known_nav:
                market_val += units * last_known_nav[sc]
            else:
                missing_any = True

        if has_units and not missing_any and market_val > 0:
            if not series:
                series.append(
                    {
                        "date": dt,
                        "market_value": float(market_val),
                        "external_flow": float(external_flow),
                        "period_return": None,
                        "days_elapsed": 0,
                        "twr_index": 1.0,
                    }
                )
            else:
                prev = series[-1]
                prev_val = prev["market_value"]
                days_elapsed = max((dt - prev["date"]).days, 1)
                # Modified Dietz / start-of-period flow adjustment:
                # cash flows on dt occurred by close of dt, so V_t - CF_t is ending wealth of V_{t-1}
                period_ret = ((float(market_val) - float(external_flow)) / prev_val) - 1.0 if prev_val > 0 else 0.0
                # Guard against extreme distortion if entire portfolio exited/re-entered on exact same date
                if period_ret <= -0.99:
                    period_ret = -0.99
                twr_idx = prev["twr_index"] * (1.0 + period_ret)
                series.append(
                    {
                        "date": dt,
                        "market_value": float(market_val),
                        "external_flow": float(external_flow),
                        "period_return": period_ret,
                        "days_elapsed": days_elapsed,
                        "twr_index": twr_idx,
                    }
                )

    return series


def _calculate_drawdown(twr_series: list[dict]) -> dict | None:
    if len(twr_series) < 2:
        return None
    peak_val = twr_series[0]["twr_index"]
    peak_date = twr_series[0]["date"]
    max_dd = 0.0
    max_peak_date = peak_date
    max_trough_date = peak_date

    for pt in twr_series:
        val = pt["twr_index"]
        if val >= peak_val:
            peak_val = val
            peak_date = pt["date"]
        dd = (val / peak_val) - 1.0
        if dd < max_dd:
            max_dd = dd
            max_peak_date = peak_date
            max_trough_date = pt["date"]

    return {
        "max_drawdown_pct": round(abs(max_dd) * 100.0, 2),
        "peak_date": max_peak_date.isoformat(),
        "trough_date": max_trough_date.isoformat(),
    }


def _calculate_volatility_and_sharpe(
    twr_series: list[dict],
    risk_free_rate_annual_pct: float = RISK_FREE_RATE_ANNUAL_PCT,
) -> dict:
    returns = [pt for pt in twr_series if pt["period_return"] is not None and pt["days_elapsed"] > 0]
    n = len(returns)
    if n < MIN_RETURN_OBSERVATIONS:
        return {
            "sufficient_data": False,
            "observations": n,
            "required_observations": MIN_RETURN_OBSERVATIONS,
            "period_std_dev_pct": None,
            "annualized_volatility_pct": None,
            "annualized_twr_pct": None,
            "sharpe_ratio": None,
        }

    raw_rets = [pt["period_return"] for pt in returns]
    mean_ret = sum(raw_rets) / n
    variance_period = sum((r - mean_ret) ** 2 for r in raw_rets) / (n - 1)
    std_period = math.sqrt(variance_period)

    # Normalize each return by sqrt(dt_years) so irregular spacing (weekends/holidays) annualizes accurately
    scaled_rets = [pt["period_return"] / math.sqrt(pt["days_elapsed"] / 365.0) for pt in returns]
    mean_scaled = sum(scaled_rets) / n
    ann_vol = math.sqrt(sum((sr - mean_scaled) ** 2 for sr in scaled_rets) / (n - 1))

    total_days = max((twr_series[-1]["date"] - twr_series[0]["date"]).days, 1)
    total_twr = twr_series[-1]["twr_index"] / twr_series[0]["twr_index"]
    ann_twr = (total_twr ** (365.0 / total_days) - 1.0) if total_twr > 0 else 0.0

    rf = risk_free_rate_annual_pct / 100.0
    sharpe = round((ann_twr - rf) / ann_vol, 3) if ann_vol > 1e-9 else None

    return {
        "sufficient_data": True,
        "observations": n,
        "required_observations": MIN_RETURN_OBSERVATIONS,
        "period_std_dev_pct": round(std_period * 100.0, 3),
        "annualized_volatility_pct": round(ann_vol * 100.0, 2),
        "annualized_twr_pct": round(ann_twr * 100.0, 2),
        "sharpe_ratio": sharpe,
    }


def _calculate_rolling_returns(twr_series: list[dict], windows_days: tuple[int, ...] = (30, 90, 180, 365)) -> dict:
    if len(twr_series) < 2:
        return {
            f"{w}d": {"available": False, "reason": "Insufficient history"} for w in windows_days
        }

    total_span = (twr_series[-1]["date"] - twr_series[0]["date"]).days
    results = {}

    for w in windows_days:
        if total_span < w:
            results[f"{w}d"] = {
                "available": False,
                "window_days": w,
                "reason": f"Requires at least {w} calendar days of history (available: {total_span} days)",
            }
            continue

        window_rets = []
        j = 0
        for i in range(len(twr_series)):
            target_start = twr_series[i]["date"] - timedelta(days=w)
            if target_start < twr_series[0]["date"]:
                continue
            while j + 1 < i and twr_series[j + 1]["date"] <= target_start:
                j += 1
            base = twr_series[j]
            if (twr_series[i]["date"] - base["date"]).days >= w * 0.8 and base["twr_index"] > 0:
                ret = (twr_series[i]["twr_index"] / base["twr_index"]) - 1.0
                # Annualize if window > 365 else absolute period return
                if w >= 365:
                    actual_days = max((twr_series[i]["date"] - base["date"]).days, 1)
                    ret = (1.0 + ret) ** (365.0 / actual_days) - 1.0
                window_rets.append(round(ret * 100.0, 2))

        if not window_rets:
            results[f"{w}d"] = {
                "available": False,
                "window_days": w,
                "reason": "Not enough matching window points",
            }
        else:
            results[f"{w}d"] = {
                "available": True,
                "window_days": w,
                "periods_count": len(window_rets),
                "min_pct": min(window_rets),
                "max_pct": max(window_rets),
                "avg_pct": round(sum(window_rets) / len(window_rets), 2),
                "latest_pct": window_rets[-1],
            }

    return results


def _fetch_benchmark_series(
    benchmark_code: str,
    start_date: date,
    end_date: date,
) -> tuple[dict | None, list[tuple[date, float]]]:
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            "SELECT code, name, description, proxy_scheme_code FROM benchmarks WHERE code = %s;",
            (benchmark_code,),
        )
        bm = cur.fetchone()
        if not bm:
            # Fallback to NIFTY_50_PROXY if requested code absent
            cur.execute(
                "SELECT code, name, description, proxy_scheme_code FROM benchmarks WHERE code = 'NIFTY_50_PROXY';"
            )
            bm = cur.fetchone()
        if not bm:
            return None, []

        code, name, desc, proxy_scheme_code = bm
        cur.execute(
            """
            SELECT nav_date, value
            FROM benchmark_history
            WHERE benchmark_code = %s AND nav_date >= %s AND nav_date <= %s
            ORDER BY nav_date ASC;
            """,
            (code, start_date, end_date),
        )
        rows = [(r[0], float(r[1])) for r in cur.fetchall()]

        if not rows and proxy_scheme_code is not None:
            cur.execute(
                """
                SELECT nav_date, nav
                FROM nav_history
                WHERE scheme_code = %s AND nav_date >= %s AND nav_date <= %s
                ORDER BY nav_date ASC;
                """,
                (proxy_scheme_code, start_date, end_date),
            )
            rows = [(r[0], float(r[1])) for r in cur.fetchall()]

        meta = {
            "code": code,
            "name": name,
            "description": desc,
            "proxy_scheme_code": proxy_scheme_code,
        }
        return meta, rows
    finally:
        cur.close()
        conn.close()


def compute_portfolio_risk_analytics(
    portfolio_id: int,
    user_id: int,
    as_of_date: date | None = None,
) -> dict:
    portfolio = get_owned_portfolio(portfolio_id, user_id)
    val_date = as_of_date or date.today()
    valuation = compute_portfolio_valuation(portfolio_id, user_id, as_of_date=val_date)

    assumptions = {
        "risk_free_rate_annual_pct": RISK_FREE_RATE_ANNUAL_PCT,
        "risk_free_rate_basis": "India 91-day T-Bill / repo proxy (6.50% p.a.)",
        "annualization_method": "Observation-cadence scaled (sigma_annual = std(r_i / sqrt(dt_i_years))), equivalent to sqrt(252) on daily trading data",
        "min_return_observations": MIN_RETURN_OBSERVATIONS,
        "benchmark_code": portfolio["benchmark_code"],
    }

    if not valuation["has_transactions"] or valuation["holdings_count"] == 0:
        return {
            "portfolio_id": portfolio_id,
            "as_of_date": val_date.isoformat(),
            "has_sufficient_data": False,
            "assumptions": assumptions,
            "explanations": METRIC_EXPLANATIONS,
            "volatility_and_sharpe": {"sufficient_data": False, "observations": 0, "required_observations": MIN_RETURN_OBSERVATIONS},
            "drawdown": None,
            "rolling_returns": {},
            "benchmark_comparison": {"available": False, "reason": "No active holdings"},
            "concentration": {},
            "asset_allocation": [],
            "amc_allocation": [],
            "sector_concentration": {
                "available": False,
                "reason": "Underlying stock-level holdings data is not provided by AMFI NAV feeds.",
            },
        }

    # Concentration & Asset Allocation from active holdings
    active_holdings = [h for h in valuation["holdings"] if h["units_held"] > 0 and h["current_value"] is not None]
    total_val = sum(h["current_value"] for h in active_holdings)

    weights = [h["allocation_pct"] for h in active_holdings]
    hhi = round(sum(w * w for w in weights), 1)
    effective_funds = round(10000.0 / hhi, 2) if hhi > 0 else 0.0
    top1_weight = max(weights) if weights else 0.0
    top3_weight = round(sum(sorted(weights, reverse=True)[:3]), 2)

    asset_buckets: dict[str, float] = {}
    amc_buckets: dict[str, float] = {}
    category_buckets: dict[str, float] = {}
    for h in active_holdings:
        ac = classify_asset_class(h.get("scheme_category"), h.get("scheme_name"))
        asset_buckets[ac] = asset_buckets.get(ac, 0.0) + h["current_value"]
        amc = h.get("amc") or "Unknown AMC"
        amc_buckets[amc] = amc_buckets.get(amc, 0.0) + h["current_value"]
        cat = h.get("scheme_category") or "Uncategorized"
        category_buckets[cat] = category_buckets.get(cat, 0.0) + h["current_value"]

    asset_allocation = sorted(
        [
            {
                "asset_class": k,
                "value": round(v, 2),
                "allocation_pct": round((v / total_val) * 100.0, 2) if total_val > 0 else 0.0,
            }
            for k, v in asset_buckets.items()
        ],
        key=lambda x: x["allocation_pct"],
        reverse=True,
    )
    amc_allocation = sorted(
        [
            {
                "amc": k,
                "value": round(v, 2),
                "allocation_pct": round((v / total_val) * 100.0, 2) if total_val > 0 else 0.0,
            }
            for k, v in amc_buckets.items()
        ],
        key=lambda x: x["allocation_pct"],
        reverse=True,
    )
    category_allocation = sorted(
        [
            {
                "category": k,
                "value": round(v, 2),
                "allocation_pct": round((v / total_val) * 100.0, 2) if total_val > 0 else 0.0,
            }
            for k, v in category_buckets.items()
        ],
        key=lambda x: x["allocation_pct"],
        reverse=True,
    )

    concentration = {
        "active_schemes_count": len(active_holdings),
        "top_1_scheme_pct": round(top1_weight, 2),
        "top_3_schemes_pct": top3_weight,
        "hhi_index": hhi,
        "effective_number_of_funds": effective_funds,
        "top_amc_pct": amc_allocation[0]["allocation_pct"] if amc_allocation else 0.0,
        "scheme_allocation": [
            {
                "scheme_code": h["scheme_code"],
                "scheme_name": h["scheme_name"],
                "allocation_pct": h["allocation_pct"],
                "current_value": h["current_value"],
            }
            for h in active_holdings
        ],
        "category_allocation": category_allocation,
    }

    # Fetch TWR series
    txs, _ = _fetch_portfolio_transactions_and_navs(portfolio_id, val_date)
    scheme_codes = list({t["scheme_code"] for t in txs})
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT scheme_code, nav_date, nav
            FROM nav_history
            WHERE scheme_code = ANY(%s)
              AND nav_date >= %s
              AND nav_date <= %s
            ORDER BY nav_date ASC;
            """,
            (scheme_codes, txs[0]["transaction_date"], val_date),
        )
        nav_rows = [(r[0], r[1], Decimal(r[2])) for r in cur.fetchall()]
    finally:
        cur.close()
        conn.close()

    twr_series = _compute_twr_series(txs, nav_rows, scheme_codes)
    vol_sharpe = _calculate_volatility_and_sharpe(twr_series)
    drawdown = _calculate_drawdown(twr_series)
    rolling = _calculate_rolling_returns(twr_series)

    # Benchmark Comparison over overlapping window
    benchmark_comp: dict = {"available": False, "reason": "Insufficient overlapping benchmark data"}
    if len(twr_series) >= 2:
        bm_meta, bm_rows = _fetch_benchmark_series(
            portfolio["benchmark_code"],
            twr_series[0]["date"],
            twr_series[-1]["date"],
        )
        if bm_meta and len(bm_rows) >= 2:
            bm_series = []
            base_bm = bm_rows[0][1]
            for idx, (dt, val) in enumerate(bm_rows):
                if idx == 0:
                    bm_series.append(
                        {
                            "date": dt,
                            "period_return": None,
                            "days_elapsed": 0,
                            "twr_index": 1.0,
                        }
                    )
                else:
                    prev_dt, prev_val = bm_rows[idx - 1]
                    bm_series.append(
                        {
                            "date": dt,
                            "period_return": (val / prev_val) - 1.0,
                            "days_elapsed": max((dt - prev_dt).days, 1),
                            "twr_index": val / base_bm,
                        }
                    )

            bm_vol_sharpe = _calculate_volatility_and_sharpe(bm_series)
            bm_dd = _calculate_drawdown(bm_series)
            bm_total_ret = round(((bm_rows[-1][1] / bm_rows[0][1]) - 1.0) * 100.0, 2)
            port_total_ret = round((twr_series[-1]["twr_index"] - 1.0) * 100.0, 2)

            # Align matching dates for Beta / Correlation if enough overlap
            port_by_dt = {p["date"]: p["period_return"] for p in twr_series if p["period_return"] is not None}
            bm_by_dt = {b["date"]: b["period_return"] for b in bm_series if b["period_return"] is not None}
            common_dts = sorted(set(port_by_dt.keys()) & set(bm_by_dt.keys()))
            beta = None
            correlation = None
            if len(common_dts) >= MIN_RETURN_OBSERVATIONS:
                px = [port_by_dt[d] for d in common_dts]
                bx = [bm_by_dt[d] for d in common_dts]
                mp, mb = sum(px) / len(px), sum(bx) / len(bx)
                cov = sum((p - mp) * (b - mb) for p, b in zip(px, bx))
                var_b = sum((b - mb) ** 2 for b in bx)
                var_p = sum((p - mp) ** 2 for p in px)
                if var_b > 1e-12:
                    beta = round(cov / var_b, 3)
                if var_b > 1e-12 and var_p > 1e-12:
                    correlation = round(cov / math.sqrt(var_p * var_b), 3)

            benchmark_comp = {
                "available": True,
                "benchmark": bm_meta,
                "window_start": bm_rows[0][0].isoformat(),
                "window_end": bm_rows[-1][0].isoformat(),
                "portfolio_twr_return_pct": port_total_ret,
                "benchmark_return_pct": bm_total_ret,
                "excess_return_pct": round(port_total_ret - bm_total_ret, 2),
                "benchmark_volatility_pct": bm_vol_sharpe["annualized_volatility_pct"],
                "benchmark_sharpe_ratio": bm_vol_sharpe["sharpe_ratio"],
                "benchmark_max_drawdown_pct": bm_dd["max_drawdown_pct"] if bm_dd else None,
                "beta": beta,
                "correlation": correlation,
                "overlapping_observations": len(common_dts),
            }

    return {
        "portfolio_id": portfolio_id,
        "as_of_date": val_date.isoformat(),
        "has_sufficient_data": vol_sharpe["sufficient_data"],
        "assumptions": assumptions,
        "explanations": METRIC_EXPLANATIONS,
        "volatility_and_sharpe": vol_sharpe,
        "drawdown": drawdown,
        "rolling_returns": rolling,
        "benchmark_comparison": benchmark_comp,
        "concentration": concentration,
        "asset_allocation": asset_allocation,
        "amc_allocation": amc_allocation,
        "sector_concentration": {
            "available": False,
            "reason": "Underlying stock-level holdings data is not provided by AMFI NAV feeds.",
        },
        "twr_series": [
            {
                "date": p["date"].isoformat(),
                "twr_index": round(p["twr_index"], 4),
                "market_value": round(p["market_value"], 2),
            }
            for p in twr_series
        ],
    }
