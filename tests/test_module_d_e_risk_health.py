from datetime import date, timedelta
import uuid
from fastapi.testclient import TestClient

from app.analytics.risk import (
    _calculate_drawdown,
    _calculate_volatility_and_sharpe,
    classify_asset_class,
)
from app.api.main import app
from app.database.connection import get_connection
from app.health.scorer import score_portfolio_health_from_data

client = TestClient(app)


def test_asset_classification():
    assert classify_asset_class("Equity Scheme - Large Cap Fund") == "Equity"
    assert classify_asset_class("Debt Scheme - Corporate Bond Fund") == "Debt"
    assert classify_asset_class("Hybrid Scheme - Balanced Advantage") == "Hybrid"
    assert classify_asset_class("Other Scheme - Gold ETF") == "Commodity"


def test_insufficient_observations_suppresses_volatility_and_sharpe():
    short_series = [
        {"date": date(2026, 9, 1) + timedelta(days=i), "period_return": 0.01 if i > 0 else None, "days_elapsed": 1 if i > 0 else 0, "twr_index": 1.0 + 0.01 * i}
        for i in range(5)
    ]
    res = _calculate_volatility_and_sharpe(short_series)
    assert res["sufficient_data"] is False
    assert res["annualized_volatility_pct"] is None
    assert res["sharpe_ratio"] is None


def test_drawdown_and_volatility_math():
    # TWR peaks at 1.20 then drops to 0.90 => max drawdown = (0.90 / 1.20 - 1) = -25.0%
    series = [
        {"date": date(2026, 1, 1), "period_return": None, "days_elapsed": 0, "twr_index": 1.0},
        {"date": date(2026, 1, 2), "period_return": 0.20, "days_elapsed": 1, "twr_index": 1.20},
        {"date": date(2026, 1, 3), "period_return": -0.25, "days_elapsed": 1, "twr_index": 0.90},
        {"date": date(2026, 1, 4), "period_return": 0.10, "days_elapsed": 1, "twr_index": 0.99},
    ]
    dd = _calculate_drawdown(series)
    assert dd is not None
    assert dd["max_drawdown_pct"] == 25.0
    assert dd["peak_date"] == "2026-01-02"
    assert dd["trough_date"] == "2026-01-03"


def test_health_score_penalizes_concentrated_high_return_portfolio():
    valuation = {
        "portfolio": {"id": 1},
        "has_transactions": True,
        "holdings_count": 1,
        "has_incomplete_valuation": False,
        "has_stale_nav": False,
        "xirr_pct": 45.0,  # high historical return
        "holdings": [
            {
                "scheme_code": 1001,
                "scheme_name": "Concentrated Small Cap",
                "units_held": 100.0,
                "current_value": 14500.0,
                "allocation_pct": 100.0,
                "plan": "Regular Plan",
                "sip_count": 0,
            }
        ],
    }
    risk = {
        "concentration": {
            "active_schemes_count": 1,
            "effective_number_of_funds": 1.0,
            "top_1_scheme_pct": 100.0,
            "top_amc_pct": 100.0,
            "hhi_index": 10000.0,
        },
        "volatility_and_sharpe": {
            "sufficient_data": True,
            "observations": 20,
            "annualized_volatility_pct": 32.0,
            "sharpe_ratio": 1.1,
        },
        "drawdown": {"max_drawdown_pct": 28.0},
        "asset_allocation": [{"asset_class": "Equity", "allocation_pct": 100.0}],
        "benchmark_comparison": {"available": False},
    }
    health = score_portfolio_health_from_data(valuation, risk, user_risk_profile="CONSERVATIVE")
    assert health["overall_score"] < 55.0
    assert health["grade"] in ("C", "D")
    assert any("concentration" in w.lower() for w in health["weaknesses"])


def test_risk_and_health_api_with_real_db_schemes():
    email = f"risk_{uuid.uuid4().hex[:10]}@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Risk Tester", "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT nh.scheme_code, MIN(nh.nav_date), MAX(nh.nav_date)
            FROM nav_history nh
            JOIN scheme_master sm ON sm.scheme_code = nh.scheme_code
            GROUP BY nh.scheme_code
            HAVING COUNT(*) >= 15
            ORDER BY MAX(nh.nav_date) DESC
            LIMIT 2;
            """
        )
        schemes = cur.fetchall()
        assert len(schemes) >= 2

        pid = client.post("/api/v1/portfolios", json={"name": "Risk Portfolio"}, headers=headers).json()["id"]
        for sc, min_dt, _ in schemes:
            cur.execute(
                "SELECT nav FROM nav_history WHERE scheme_code = %s AND nav_date = %s;",
                (sc, min_dt),
            )
            nav_val = float(cur.fetchone()[0])
            resp = client.post(
                f"/api/v1/portfolios/{pid}/transactions",
                json={
                    "scheme_code": sc,
                    "transaction_type": "SIP",
                    "transaction_date": min_dt.isoformat(),
                    "nav": nav_val,
                    "units": 100.0,
                    "amount": round(nav_val * 100.0, 2),
                },
                headers=headers,
            )
            assert resp.status_code == 201

        risk_resp = client.get(f"/api/v1/portfolios/{pid}/analytics/risk", headers=headers)
        assert risk_resp.status_code == 200
        rdata = risk_resp.json()
        assert rdata["has_sufficient_data"] is True
        assert rdata["volatility_and_sharpe"]["annualized_volatility_pct"] is not None
        assert rdata["drawdown"] is not None
        assert rdata["sector_concentration"]["available"] is False
        assert rdata["benchmark_comparison"]["available"] is True

        health_resp = client.get(f"/api/v1/portfolios/{pid}/analytics/health", headers=headers)
        assert health_resp.status_code == 200
        hdata = health_resp.json()
        assert 0 <= hdata["overall_score"] <= 100
        assert len(hdata["factor_breakdown"]) == 6
    finally:
        cur.execute("DELETE FROM users WHERE email = %s;", (email,))
        conn.commit()
        cur.close()
        conn.close()
