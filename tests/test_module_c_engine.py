from datetime import date
from decimal import Decimal
import uuid
from fastapi.testclient import TestClient

from app.api.main import app
from app.database.connection import get_connection
from app.portfolio.engine import (
    calculate_cagr,
    calculate_xirr,
    compute_scheme_fifo_state,
)

client = TestClient(app)


def test_cagr_exact_and_edge_cases():
    # 100 -> 121 over 2 years (730 days) => exactly 10.00% CAGR
    cagr = calculate_cagr(100.0, 121.0, date(2024, 1, 1), date(2025, 12, 31))
    assert abs(cagr - 10.0) < 0.01

    # Too short holding period (< 30 days) => None
    assert calculate_cagr(100.0, 120.0, date(2026, 1, 1), date(2026, 1, 15)) is None

    # Zero / negative beginning value => None
    assert calculate_cagr(0.0, 100.0, date(2025, 1, 1), date(2026, 1, 1)) is None


def test_xirr_independently_verified_cases():
    # Case 1: Single lump sum -10,000 -> +12,100 over 730 days => 10.0%
    xirr1 = calculate_xirr([(date(2024, 1, 1), -10000.0), (date(2025, 12, 31), 12100.0)])
    assert xirr1 is not None
    assert abs(xirr1 - 10.0) < 0.01

    # Case 2: SIP cash flows — verify resulting XIRR solves NPV(r) == 0
    flows = [
        (date(2025, 1, 1), -1000.0),
        (date(2025, 2, 1), -1000.0),
        (date(2025, 3, 1), -1000.0),
        (date(2025, 4, 1), -1000.0),
        (date(2026, 1, 1), 4600.0),
    ]
    xirr2 = calculate_xirr(flows)
    assert xirr2 is not None and xirr2 > 0
    r = xirr2 / 100.0
    d0 = flows[0][0]
    npv = sum(amt / ((1.0 + r) ** ((d - d0).days / 365.0)) for d, amt in flows)
    assert abs(npv) < 0.01

    # Case 3: Loss scenario (-50% over 1 year)
    xirr_loss = calculate_xirr([(date(2025, 1, 1), -10000.0), (date(2026, 1, 1), 5000.0)])
    assert xirr_loss is not None
    assert abs(xirr_loss - (-50.0)) < 0.05

    # Case 4: Same-sign cash flows => None
    assert calculate_xirr([(date(2025, 1, 1), -1000.0), (date(2025, 2, 1), -1000.0)]) is None


def test_fifo_multiple_purchases_partial_redemption_with_charges():
    txs = [
        {
            "id": 1,
            "transaction_type": "PURCHASE",
            "transaction_date": date(2025, 1, 10),
            "nav": Decimal("50"),
            "units": Decimal("100"),
            "amount": Decimal("5000"),
            "charges": Decimal("10"),
        },
        {
            "id": 2,
            "transaction_type": "SIP",
            "transaction_date": date(2025, 3, 10),
            "nav": Decimal("60"),
            "units": Decimal("100"),
            "amount": Decimal("6000"),
            "charges": Decimal("0"),
        },
        {
            "id": 3,
            "transaction_type": "REDEMPTION",
            "transaction_date": date(2025, 6, 10),
            "nav": Decimal("70"),
            "units": Decimal("150"),
            "amount": Decimal("10500"),
            "charges": Decimal("15"),
        },
    ]

    state = compute_scheme_fifo_state(txs)
    assert state["units_held"] == Decimal("50")
    assert state["cost_basis_remaining"] == Decimal("3000")
    assert state["realized_pnl"] == Decimal("2475")
    assert state["total_invested_gross"] == Decimal("11010")
    assert state["total_redeemed_net"] == Decimal("10485")
    assert state["sip_count"] == 1
    assert state["purchase_count"] == 1
    assert state["redemption_count"] == 1


def test_portfolio_engine_api_end_to_end_and_missing_nav():
    email = f"eng_{uuid.uuid4().hex[:10]}@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Engine Tester", "password": "Password123!"},
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    conn = get_connection()
    cur = conn.cursor()
    try:
        # Pick a scheme with at least 5 NAV points in DB
        cur.execute(
            """
            SELECT scheme_code, MIN(nav_date), MAX(nav_date)
            FROM nav_history
            GROUP BY scheme_code
            HAVING COUNT(*) >= 5
            ORDER BY MAX(nav_date) DESC
            LIMIT 1;
            """
        )
        scheme_code, min_dt, max_dt = cur.fetchone()
        cur.execute(
            "SELECT nav_date, nav FROM nav_history WHERE scheme_code = %s ORDER BY nav_date ASC LIMIT 1;",
            (scheme_code,),
        )
        first_dt, first_nav = cur.fetchone()

        pid = client.post("/api/v1/portfolios", json={"name": "Engine Portfolio"}, headers=headers).json()["id"]

        # 1. Zero investment state
        empty_sum = client.get(f"/api/v1/portfolios/{pid}/summary", headers=headers).json()
        assert empty_sum["has_transactions"] is False
        assert empty_sum["current_market_value"] == 0.0
        assert empty_sum["xirr_pct"] is None

        # 2. Add real purchase on earliest available NAV date
        units = 100.0
        amount = round(float(first_nav) * units, 2)
        tx_resp = client.post(
            f"/api/v1/portfolios/{pid}/transactions",
            json={
                "scheme_code": scheme_code,
                "transaction_type": "PURCHASE",
                "transaction_date": first_dt.isoformat(),
                "nav": float(first_nav),
                "units": units,
                "amount": amount,
            },
            headers=headers,
        )
        assert tx_resp.status_code == 201

        summary = client.get(
            f"/api/v1/portfolios/{pid}/summary",
            params={"as_of_date": max_dt.isoformat()},
            headers=headers,
        ).json()
        assert summary["has_transactions"] is True
        assert summary["has_incomplete_valuation"] is False
        assert summary["holdings_count"] == 1
        assert summary["holdings"][0]["allocation_pct"] == 100.0

        # Overview & valuation history
        overview = client.get(
            "/api/v1/portfolios/overview",
            params={"as_of_date": max_dt.isoformat()},
            headers=headers,
        ).json()
        assert overview["portfolio_count"] == 1
        assert overview["portfolios"][0]["allocation_pct"] == 100.0

        hist = client.get(
            f"/api/v1/portfolios/{pid}/valuation-history",
            params={"end_date": max_dt.isoformat()},
            headers=headers,
        ).json()
        assert len(hist["points"]) >= 5

        # 3. Missing NAV scheme (no NAV records exist in nav_history) -> must flag incomplete valuation
        cur.execute(
            """
            SELECT sm.scheme_code
            FROM scheme_master sm
            LEFT JOIN nav_history nh ON nh.scheme_code = sm.scheme_code
            WHERE nh.id IS NULL
            LIMIT 1;
            """
        )
        no_nav_row = cur.fetchone()
        if no_nav_row:
            no_nav_code = no_nav_row[0]
            client.post(
                f"/api/v1/portfolios/{pid}/transactions",
                json={
                    "scheme_code": no_nav_code,
                    "transaction_type": "PURCHASE",
                    "transaction_date": "2026-09-01",
                    "nav": 10.0,
                    "units": 50.0,
                    "amount": 500.0,
                },
                headers=headers,
            )
            inc_summary = client.get(
                f"/api/v1/portfolios/{pid}/summary",
                params={"as_of_date": max_dt.isoformat()},
                headers=headers,
            ).json()
            assert inc_summary["has_incomplete_valuation"] is True
            assert inc_summary["current_market_value"] is None
    finally:
        cur.execute("DELETE FROM users WHERE email = %s;", (email,))
        conn.commit()
        cur.close()
        conn.close()
