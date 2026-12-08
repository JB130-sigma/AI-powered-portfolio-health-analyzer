from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Iterable

from app.database.connection import get_connection
from app.portfolio.service import get_owned_portfolio, list_portfolios

DAYS_PER_YEAR = 365.0
MIN_DAYS_FOR_CAGR = 30
STALE_NAV_THRESHOLD_DAYS = 7

VALUATION_POLICY_DESCRIPTION = (
    "Units are accounted on a First-In-First-Out (FIFO) basis including transaction charges "
    "in cost basis and deducting them from redemption proceeds. Current valuation uses the "
    "latest verified NAV on or before the valuation date (carry-forward policy for non-trading "
    "days). Holdings whose latest NAV is older than 7 days are flagged as stale; holdings with "
    "no NAV history are marked MISSING_NAV and excluded from fabricated estimates."
)


@dataclass
class FifoLot:
    acquisition_date: date
    remaining_units: Decimal
    cost_per_unit: Decimal  # includes proportional purchase charges


def calculate_cagr(
    beginning_value: float,
    ending_value: float,
    start_date: date,
    end_date: date,
    min_days: int = MIN_DAYS_FOR_CAGR,
) -> float | None:
    """
    Compute annualized Compound Annual Growth Rate (%) = ((end / begin) ** (365 / days) - 1) * 100.
    Returns None if inputs are non-positive or holding duration < min_days.
    """
    if beginning_value <= 0 or ending_value <= 0:
        return None
    days = (end_date - start_date).days
    if days < min_days:
        return None
    years = days / DAYS_PER_YEAR
    return round(((ending_value / beginning_value) ** (1.0 / years) - 1.0) * 100.0, 4)


def calculate_xirr(cash_flows: Iterable[tuple[date, float]]) -> float | None:
    """
    Compute annual XIRR (%) using exact day counts (ACT/365) via Newton-Raphson
    with bracketed bisection fallback.

    Returns percentage (e.g., 12.5 for 12.5% p.a.) or None when undefined.
    """
    flows = sorted((d, float(amt)) for d, amt in cash_flows if abs(amt) > 1e-9)
    if len(flows) < 2:
        return None

    has_pos = any(amt > 0 for _, amt in flows)
    has_neg = any(amt < 0 for _, amt in flows)
    if not (has_pos and has_neg):
        return None

    d0 = flows[0][0]
    if flows[-1][0] == d0:
        return None

    years_list = [((d - d0).days / DAYS_PER_YEAR, amt) for d, amt in flows]

    def npv(rate: float) -> float:
        base = 1.0 + rate
        if base <= 0.0:
            return float("inf")
        return sum(amt / (base ** t) for t, amt in years_list)

    def d_npv(rate: float) -> float:
        base = 1.0 + rate
        if base <= 0.0:
            return float("nan")
        return sum(-t * amt / (base ** (t + 1.0)) for t, amt in years_list if t != 0.0)

    # 1. Newton-Raphson across multiple starting guesses
    for guess in (0.12, 0.05, 0.25, -0.1, 0.5, -0.4, 1.0):
        rate = guess
        for _ in range(100):
            if rate <= -0.999999 or rate > 100.0:
                break
            val = npv(rate)
            if abs(val) < 1e-7:
                return round(rate * 100.0, 4)
            deriv = d_npv(rate)
            if deriv == 0.0 or deriv != deriv:  # zero or NaN
                break
            next_rate = rate - val / deriv
            if abs(next_rate - rate) < 1e-9 and abs(npv(next_rate)) < 1e-5:
                return round(next_rate * 100.0, 4)
            rate = next_rate

    # 2. Bracketed bisection fallback across sub-intervals in (-0.999, 20.0]
    grid = [-0.999, -0.95, -0.8, -0.5, -0.2, -0.05, 0.0, 0.05, 0.15, 0.3, 0.6, 1.0, 2.0, 5.0, 10.0, 20.0]
    for i in range(len(grid) - 1):
        lo, hi = grid[i], grid[i + 1]
        f_lo, f_hi = npv(lo), npv(hi)
        if f_lo == 0.0:
            return round(lo * 100.0, 4)
        if f_lo * f_hi < 0:
            for _ in range(120):
                mid = (lo + hi) / 2.0
                f_mid = npv(mid)
                if abs(f_mid) < 1e-7 or (hi - lo) / 2.0 < 1e-9:
                    return round(mid * 100.0, 4)
                if f_lo * f_mid <= 0:
                    hi, f_hi = mid, f_mid
                else:
                    lo, f_lo = mid, f_mid

    return None


def compute_scheme_fifo_state(tx_list: list[dict]) -> dict:
    """
    Process chronologically ordered transactions for a single scheme using FIFO lots.

    Each transaction dict must contain:
      transaction_date, transaction_type, nav, units, amount, charges
    """
    ordered = sorted(
        tx_list,
        key=lambda t: (t["transaction_date"], 1 if t["transaction_type"] == "REDEMPTION" else 0, t.get("id", 0)),
    )

    lots: list[FifoLot] = []
    realized_pnl = Decimal("0")
    total_invested_gross = Decimal("0")
    total_redeemed_net = Decimal("0")
    total_dividends = Decimal("0")
    total_charges = Decimal("0")
    cash_flows: list[tuple[date, float]] = []
    sip_count = 0
    purchase_count = 0
    redemption_count = 0

    for tx in ordered:
        tx_type = tx["transaction_type"]
        tx_date: date = tx["transaction_date"]
        units = Decimal(tx["units"])
        amount = Decimal(tx["amount"])
        charges = Decimal(tx.get("charges") or 0)
        total_charges += charges

        if tx_type in ("PURCHASE", "SIP"):
            if tx_type == "SIP":
                sip_count += 1
            else:
                purchase_count += 1
            total_cost = amount + charges
            cost_per_unit = total_cost / units
            lots.append(
                FifoLot(
                    acquisition_date=tx_date,
                    remaining_units=units,
                    cost_per_unit=cost_per_unit,
                )
            )
            total_invested_gross += total_cost
            cash_flows.append((tx_date, -float(total_cost)))

        elif tx_type == "REDEMPTION":
            redemption_count += 1
            net_proceeds = amount - charges
            total_redeemed_net += net_proceeds
            cash_flows.append((tx_date, float(net_proceeds)))

            units_to_redeem = units
            redeemed_cost = Decimal("0")
            for lot in lots:
                if units_to_redeem <= Decimal("0"):
                    break
                if lot.remaining_units <= Decimal("0"):
                    continue
                consume = min(lot.remaining_units, units_to_redeem)
                redeemed_cost += consume * lot.cost_per_unit
                lot.remaining_units -= consume
                units_to_redeem -= consume

            if units_to_redeem > Decimal("0.000001"):
                raise ValueError(
                    f"Redemption exceeds held units on {tx_date.isoformat()} by {units_to_redeem}"
                )
            lots = [lot for lot in lots if lot.remaining_units > Decimal("0.000001")]
            realized_pnl += net_proceeds - redeemed_cost

        elif tx_type == "DIVIDEND":
            total_dividends += amount
            cash_flows.append((tx_date, float(amount)))

    units_held = sum((lot.remaining_units for lot in lots), Decimal("0"))
    cost_basis_remaining = sum((lot.remaining_units * lot.cost_per_unit for lot in lots), Decimal("0"))
    first_tx_date = ordered[0]["transaction_date"] if ordered else None

    return {
        "units_held": units_held,
        "cost_basis_remaining": cost_basis_remaining,
        "realized_pnl": realized_pnl,
        "total_invested_gross": total_invested_gross,
        "total_redeemed_net": total_redeemed_net,
        "total_dividends": total_dividends,
        "total_charges": total_charges,
        "cash_flows": cash_flows,
        "first_tx_date": first_tx_date,
        "sip_count": sip_count,
        "purchase_count": purchase_count,
        "redemption_count": redemption_count,
    }


def _fetch_portfolio_transactions_and_navs(portfolio_id: int, as_of_date: date) -> tuple[list[dict], dict[int, dict]]:
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT
                t.id, t.scheme_code, sm.scheme_name, sm.amc, sm.scheme_category, sm.scheme_type,
                sm.plan, sm.scheme_nav_name,
                t.transaction_type, t.transaction_date, t.nav, t.units, t.amount, t.charges
            FROM transactions t
            JOIN scheme_master sm ON sm.scheme_code = t.scheme_code
            WHERE t.portfolio_id = %s AND t.transaction_date <= %s
            ORDER BY t.transaction_date ASC, t.id ASC;
            """,
            (portfolio_id, as_of_date),
        )
        txs = [
            {
                "id": r[0],
                "scheme_code": r[1],
                "scheme_name": r[2],
                "amc": r[3],
                "scheme_category": r[4],
                "scheme_type": r[5],
                "plan": r[6] or (
                    "Direct Plan"
                    if r[7] and "direct" in r[7].lower()
                    else ("Regular Plan" if r[7] and "regular" in r[7].lower() else None)
                ),
                "transaction_type": r[8],
                "transaction_date": r[9],
                "nav": Decimal(r[10]),
                "units": Decimal(r[11]),
                "amount": Decimal(r[12]),
                "charges": Decimal(r[13]),
            }
            for r in cur.fetchall()
        ]

        scheme_codes = list({t["scheme_code"] for t in txs})
        latest_navs: dict[int, dict] = {}
        if scheme_codes:
            cur.execute(
                """
                SELECT DISTINCT ON (scheme_code) scheme_code, nav, nav_date
                FROM nav_history
                WHERE scheme_code = ANY(%s) AND nav_date <= %s
                ORDER BY scheme_code, nav_date DESC;
                """,
                (scheme_codes, as_of_date),
            )
            for sc, nav_val, nav_dt in cur.fetchall():
                stale_days = (as_of_date - nav_dt).days
                latest_navs[sc] = {
                    "nav": Decimal(nav_val),
                    "nav_date": nav_dt,
                    "stale_days": stale_days,
                    "is_stale": stale_days > STALE_NAV_THRESHOLD_DAYS,
                }
        return txs, latest_navs
    finally:
        cur.close()
        conn.close()


def compute_portfolio_valuation(
    portfolio_id: int,
    user_id: int,
    as_of_date: date | None = None,
) -> dict:
    """
    Compute complete, accurate valuation, P&L, XIRR, CAGR, and fund-wise allocations
    for a user-owned portfolio.
    """
    portfolio = get_owned_portfolio(portfolio_id, user_id)
    val_date = as_of_date or date.today()
    txs, latest_navs = _fetch_portfolio_transactions_and_navs(portfolio_id, val_date)

    if not txs:
        return {
            "portfolio": portfolio,
            "as_of_date": val_date.isoformat(),
            "valuation_policy": VALUATION_POLICY_DESCRIPTION,
            "has_transactions": False,
            "has_incomplete_valuation": False,
            "has_stale_nav": False,
            "total_invested_gross": 0.0,
            "cost_basis_remaining": 0.0,
            "total_redeemed_net": 0.0,
            "total_dividends": 0.0,
            "total_charges": 0.0,
            "current_market_value": 0.0,
            "unrealized_pnl": 0.0,
            "realized_pnl": 0.0,
            "total_pnl": 0.0,
            "absolute_return_pct": None,
            "cagr_pct": None,
            "xirr_pct": None,
            "holdings_count": 0,
            "holdings": [],
        }

    by_scheme: dict[int, list[dict]] = {}
    scheme_meta: dict[int, dict] = {}
    for tx in txs:
        sc = tx["scheme_code"]
        by_scheme.setdefault(sc, []).append(tx)
        if sc not in scheme_meta:
            scheme_meta[sc] = {
                "scheme_code": sc,
                "scheme_name": tx["scheme_name"],
                "amc": tx["amc"],
                "scheme_category": tx["scheme_category"],
                "scheme_type": tx["scheme_type"],
                "plan": tx.get("plan"),
            }

    all_cash_flows: list[tuple[date, float]] = []
    total_invested_gross = Decimal("0")
    total_cost_basis_remaining = Decimal("0")
    total_redeemed_net = Decimal("0")
    total_dividends = Decimal("0")
    total_charges = Decimal("0")
    total_market_value = Decimal("0")
    total_realized_pnl = Decimal("0")
    total_unrealized_pnl = Decimal("0")
    has_incomplete_valuation = False
    has_stale_nav = False
    latest_portfolio_nav_date: date | None = None

    holdings: list[dict] = []

    for sc, sc_txs in by_scheme.items():
        state = compute_scheme_fifo_state(sc_txs)
        meta = scheme_meta[sc]
        units_held = state["units_held"]
        cost_basis = state["cost_basis_remaining"]
        realized = state["realized_pnl"]

        total_invested_gross += state["total_invested_gross"]
        total_cost_basis_remaining += cost_basis
        total_redeemed_net += state["total_redeemed_net"]
        total_dividends += state["total_dividends"]
        total_charges += state["total_charges"]
        total_realized_pnl += realized
        all_cash_flows.extend(state["cash_flows"])

        nav_info = latest_navs.get(sc)
        if units_held > Decimal("0.000001"):
            if nav_info is None:
                has_incomplete_valuation = True
                current_nav = None
                nav_date_used = None
                stale_days = None
                is_stale = False
                valuation_status = "MISSING_NAV"
                current_value = None
                unrealized = None
                abs_ret = None
                scheme_cagr = None
                scheme_xirr = None
            else:
                current_nav = nav_info["nav"]
                nav_date_used = nav_info["nav_date"]
                stale_days = nav_info["stale_days"]
                is_stale = nav_info["is_stale"]
                if is_stale:
                    has_stale_nav = True
                if latest_portfolio_nav_date is None or nav_date_used > latest_portfolio_nav_date:
                    latest_portfolio_nav_date = nav_date_used
                valuation_status = "STALE_CARRY_FORWARD" if is_stale else "CURRENT"
                current_value = units_held * current_nav
                unrealized = current_value - cost_basis
                total_market_value += current_value
                total_unrealized_pnl += unrealized

                abs_ret = (
                    round(float((unrealized / cost_basis) * Decimal("100")), 2)
                    if cost_basis > 0
                    else None
                )
                scheme_cagr = (
                    calculate_cagr(
                        float(cost_basis),
                        float(current_value),
                        state["first_tx_date"],
                        nav_date_used,
                    )
                    if state["first_tx_date"]
                    else None
                )
                scheme_xirr = calculate_xirr(
                    state["cash_flows"] + [(nav_date_used, float(current_value))]
                )
        else:
            # Fully exited position
            current_nav = nav_info["nav"] if nav_info else None
            nav_date_used = nav_info["nav_date"] if nav_info else None
            stale_days = nav_info["stale_days"] if nav_info else None
            is_stale = False
            valuation_status = "EXITED"
            current_value = Decimal("0")
            unrealized = Decimal("0")
            abs_ret = (
                round(float((realized / state["total_invested_gross"]) * Decimal("100")), 2)
                if state["total_invested_gross"] > 0
                else None
            )
            scheme_cagr = None
            scheme_xirr = calculate_xirr(state["cash_flows"])

        holdings.append(
            {
                **meta,
                "units_held": round(float(units_held), 6),
                "average_cost_per_unit": round(float(cost_basis / units_held), 4)
                if units_held > Decimal("0.000001")
                else None,
                "cost_basis_remaining": round(float(cost_basis), 2),
                "total_invested_gross": round(float(state["total_invested_gross"]), 2),
                "total_redeemed_net": round(float(state["total_redeemed_net"]), 2),
                "total_dividends": round(float(state["total_dividends"]), 2),
                "current_nav": round(float(current_nav), 4) if current_nav is not None else None,
                "nav_date": nav_date_used.isoformat() if nav_date_used else None,
                "stale_days": stale_days,
                "is_stale_nav": is_stale,
                "valuation_status": valuation_status,
                "current_value": round(float(current_value), 2) if current_value is not None else None,
                "unrealized_pnl": round(float(unrealized), 2) if unrealized is not None else None,
                "realized_pnl": round(float(realized), 2),
                "absolute_return_pct": abs_ret,
                "cagr_pct": scheme_cagr,
                "xirr_pct": scheme_xirr,
                "allocation_pct": 0.0,  # populated below
                "sip_count": state["sip_count"],
                "purchase_count": state["purchase_count"],
                "redemption_count": state["redemption_count"],
            }
        )

    # Compute fund-wise allocation %
    for h in holdings:
        if h["current_value"] is not None and total_market_value > 0:
            h["allocation_pct"] = round((h["current_value"] / float(total_market_value)) * 100.0, 2)

    holdings.sort(key=lambda h: (h["current_value"] or 0.0), reverse=True)

    terminal_date = latest_portfolio_nav_date or val_date
    if total_market_value > 0:
        all_cash_flows.append((terminal_date, float(total_market_value)))

    portfolio_xirr = calculate_xirr(all_cash_flows) if not has_incomplete_valuation else None

    first_date = txs[0]["transaction_date"]
    total_pnl = total_unrealized_pnl + total_realized_pnl + total_dividends
    abs_return_pct = (
        round(float((total_pnl / total_invested_gross) * Decimal("100")), 2)
        if total_invested_gross > 0 and not has_incomplete_valuation
        else None
    )

    # Portfolio-level CAGR is only meaningful on remaining open cost basis when valuation is complete
    portfolio_cagr = (
        calculate_cagr(
            float(total_cost_basis_remaining),
            float(total_market_value),
            first_date,
            terminal_date,
        )
        if not has_incomplete_valuation and total_cost_basis_remaining > 0 and total_market_value > 0
        else None
    )

    active_holdings_count = sum(1 for h in holdings if h["units_held"] > 0)

    return {
        "portfolio": portfolio,
        "as_of_date": val_date.isoformat(),
        "effective_nav_date": terminal_date.isoformat(),
        "valuation_policy": VALUATION_POLICY_DESCRIPTION,
        "has_transactions": True,
        "has_incomplete_valuation": has_incomplete_valuation,
        "has_stale_nav": has_stale_nav,
        "total_invested_gross": round(float(total_invested_gross), 2),
        "cost_basis_remaining": round(float(total_cost_basis_remaining), 2),
        "total_redeemed_net": round(float(total_redeemed_net), 2),
        "total_dividends": round(float(total_dividends), 2),
        "total_charges": round(float(total_charges), 2),
        "current_market_value": round(float(total_market_value), 2)
        if not has_incomplete_valuation
        else None,
        "unrealized_pnl": round(float(total_unrealized_pnl), 2)
        if not has_incomplete_valuation
        else None,
        "realized_pnl": round(float(total_realized_pnl), 2),
        "total_pnl": round(float(total_pnl), 2) if not has_incomplete_valuation else None,
        "absolute_return_pct": abs_return_pct,
        "cagr_pct": portfolio_cagr,
        "xirr_pct": portfolio_xirr,
        "holdings_count": active_holdings_count,
        "holdings": holdings,
    }


def compute_user_overview(user_id: int, as_of_date: date | None = None) -> dict:
    """Aggregate all portfolios owned by user_id and compute portfolio-wise allocations."""
    portfolios = list_portfolios(user_id)
    summaries = [compute_portfolio_valuation(p["id"], user_id, as_of_date=as_of_date) for p in portfolios]

    total_value = sum(s["current_market_value"] or 0.0 for s in summaries)
    total_cost = sum(s["cost_basis_remaining"] for s in summaries)
    total_invested = sum(s["total_invested_gross"] for s in summaries)
    total_unrealized = sum(s["unrealized_pnl"] or 0.0 for s in summaries)
    total_realized = sum(s["realized_pnl"] for s in summaries)
    total_dividends = sum(s["total_dividends"] for s in summaries)

    portfolio_allocations = []
    for s in summaries:
        val = s["current_market_value"] or 0.0
        portfolio_allocations.append(
            {
                "portfolio_id": s["portfolio"]["id"],
                "portfolio_name": s["portfolio"]["name"],
                "current_market_value": s["current_market_value"],
                "cost_basis_remaining": s["cost_basis_remaining"],
                "unrealized_pnl": s["unrealized_pnl"],
                "realized_pnl": s["realized_pnl"],
                "xirr_pct": s["xirr_pct"],
                "holdings_count": s["holdings_count"],
                "allocation_pct": round((val / total_value) * 100.0, 2) if total_value > 0 else 0.0,
            }
        )

    return {
        "portfolio_count": len(portfolios),
        "total_invested_gross": round(total_invested, 2),
        "cost_basis_remaining": round(total_cost, 2),
        "current_market_value": round(total_value, 2),
        "unrealized_pnl": round(total_unrealized, 2),
        "realized_pnl": round(total_realized, 2),
        "total_dividends": round(total_dividends, 2),
        "total_pnl": round(total_unrealized + total_realized + total_dividends, 2),
        "portfolios": portfolio_allocations,
    }


def compute_portfolio_history(
    portfolio_id: int,
    user_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict:
    """
    Reconstruct daily portfolio valuation series across dates where NAV data exists
    using actual chronological unit balances and carry-forward NAV policy.
    """
    get_owned_portfolio(portfolio_id, user_id)
    val_end = end_date or date.today()
    txs, _ = _fetch_portfolio_transactions_and_navs(portfolio_id, val_end)
    if not txs:
        return {"portfolio_id": portfolio_id, "points": []}

    first_date = start_date or txs[0]["transaction_date"]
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
            (scheme_codes, first_date, val_end),
        )
        nav_rows = cur.fetchall()
    finally:
        cur.close()
        conn.close()

    if not nav_rows:
        return {"portfolio_id": portfolio_id, "points": []}

    nav_dates = sorted({r[1] for r in nav_rows})
    nav_lookup: dict[tuple[int, date], Decimal] = {(r[0], r[1]): Decimal(r[2]) for r in nav_rows}

    last_known_nav: dict[int, Decimal] = {}
    tx_idx = 0
    lots_by_scheme: dict[int, list[FifoLot]] = {}
    points: list[dict] = []

    for dt in nav_dates:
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
            elif tx["transaction_type"] == "REDEMPTION":
                rem = tx["units"]
                for lot in sc_lots:
                    if rem <= 0:
                        break
                    consume = min(lot.remaining_units, rem)
                    lot.remaining_units -= consume
                    rem -= consume
                lots_by_scheme[sc] = [l for l in sc_lots if l.remaining_units > Decimal("0.000001")]
            tx_idx += 1

        for sc in scheme_codes:
            if (sc, dt) in nav_lookup:
                last_known_nav[sc] = nav_lookup[(sc, dt)]

        invested_cost = Decimal("0")
        market_val = Decimal("0")
        missing_any = False

        for sc, sc_lots in lots_by_scheme.items():
            units = sum((l.remaining_units for l in sc_lots), Decimal("0"))
            if units <= Decimal("0.000001"):
                continue
            cost = sum((l.remaining_units * l.cost_per_unit for l in sc_lots), Decimal("0"))
            invested_cost += cost
            if sc in last_known_nav:
                market_val += units * last_known_nav[sc]
            else:
                missing_any = True

        if invested_cost > 0 or market_val > 0:
            points.append(
                {
                    "date": dt.isoformat(),
                    "cost_basis": round(float(invested_cost), 2),
                    "market_value": round(float(market_val), 2) if not missing_any else None,
                }
            )

    return {"portfolio_id": portfolio_id, "points": points}
