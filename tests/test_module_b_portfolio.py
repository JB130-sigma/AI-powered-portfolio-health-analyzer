import uuid
from fastapi.testclient import TestClient

from app.api.main import app
from app.database.connection import get_connection

client = TestClient(app)


def _register_test_user(prefix: str = "user") -> tuple[dict, str]:
    email = f"{prefix}_{uuid.uuid4().hex[:10]}@example.com"
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": f"Test {prefix}",
            "password": "StrongPassword123!",
            "risk_profile": "MODERATE",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["user"], data["access_token"]


def _cleanup_user(email: str) -> None:
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM users WHERE email = %s;", (email,))
        conn.commit()
    finally:
        cur.close()
        conn.close()


def _get_any_active_scheme() -> int:
    resp = client.get("/api/v1/schemes/search", params={"limit": 1})
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) > 0
    return items[0]["scheme_code"]


def test_auth_and_authorization_isolation():
    user_a, token_a = _register_test_user("usera")
    user_b, token_b = _register_test_user("userb")
    try:
        # Unauthenticated check
        assert client.get("/api/v1/portfolios").status_code == 401

        # Create portfolio as user A
        p_resp = client.post(
            "/api/v1/portfolios",
            json={"name": "Core Wealth", "description": "Long-term SIPs"},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert p_resp.status_code == 201
        pid = p_resp.json()["id"]

        # User B cannot read, update, or delete User A's portfolio
        assert (
            client.get(f"/api/v1/portfolios/{pid}", headers={"Authorization": f"Bearer {token_b}"}).status_code
            == 403
        )
        assert (
            client.delete(
                f"/api/v1/portfolios/{pid}", headers={"Authorization": f"Bearer {token_b}"}
            ).status_code
            == 403
        )

        # Login & profile update
        login_resp = client.post(
            "/api/v1/auth/login",
            json={"email": user_a["email"], "password": "StrongPassword123!"},
        )
        assert login_resp.status_code == 200
        assert login_resp.json()["user"]["email"] == user_a["email"]

        me_update = client.put(
            "/api/v1/auth/me",
            json={"risk_profile": "AGGRESSIVE"},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert me_update.status_code == 200
        assert me_update.json()["risk_profile"] == "AGGRESSIVE"
    finally:
        _cleanup_user(user_a["email"])
        _cleanup_user(user_b["email"])


def test_transactions_validation_and_csv_roundtrip():
    user, token = _register_test_user("txuser")
    headers = {"Authorization": f"Bearer {token}"}
    scheme_code = _get_any_active_scheme()
    try:
        pid = client.post("/api/v1/portfolios", json={"name": "Growth"}, headers=headers).json()["id"]

        # Negative units rejected (422)
        bad_tx = client.post(
            f"/api/v1/portfolios/{pid}/transactions",
            json={
                "scheme_code": scheme_code,
                "transaction_type": "PURCHASE",
                "transaction_date": "2026-09-01",
                "nav": 50.0,
                "units": -10.0,
                "amount": 500.0,
            },
            headers=headers,
        )
        assert bad_tx.status_code == 422

        # Valid purchase: 100 units @ 50
        tx1 = client.post(
            f"/api/v1/portfolios/{pid}/transactions",
            json={
                "scheme_code": scheme_code,
                "transaction_type": "PURCHASE",
                "transaction_date": "2026-09-01",
                "nav": 50.0,
                "units": 100.0,
                "amount": 5000.0,
                "charges": 10.0,
            },
            headers=headers,
        )
        assert tx1.status_code == 201
        tx1_id = tx1.json()["id"]

        # Over-redemption rejected (trying to redeem 150 when holding 100)
        over_red = client.post(
            f"/api/v1/portfolios/{pid}/transactions",
            json={
                "scheme_code": scheme_code,
                "transaction_type": "REDEMPTION",
                "transaction_date": "2026-09-15",
                "nav": 55.0,
                "units": 150.0,
                "amount": 8250.0,
            },
            headers=headers,
        )
        assert over_red.status_code == 422

        # Valid partial redemption: 40 units
        tx2 = client.post(
            f"/api/v1/portfolios/{pid}/transactions",
            json={
                "scheme_code": scheme_code,
                "transaction_type": "REDEMPTION",
                "transaction_date": "2026-09-15",
                "nav": 55.0,
                "units": 40.0,
                "amount": 2200.0,
            },
            headers=headers,
        )
        assert tx2.status_code == 201

        # Deleting purchase while redemption exists must be blocked
        del_p = client.delete(f"/api/v1/portfolios/{pid}/transactions/{tx1_id}", headers=headers)
        assert del_p.status_code == 422

        # CSV export & re-import (duplicate detection skips all existing rows)
        csv_export = client.get(f"/api/v1/portfolios/{pid}/transactions/export-csv", headers=headers)
        assert csv_export.status_code == 200
        assert "PURCHASE" in csv_export.text

        reimport = client.post(
            f"/api/v1/portfolios/{pid}/transactions/import-csv",
            files={"file": ("tx.csv", csv_export.content, "text/csv")},
            headers=headers,
        )
        assert reimport.status_code == 200
        assert reimport.json()["imported"] == 0
        assert reimport.json()["skipped_duplicates"] == 2
    finally:
        _cleanup_user(user["email"])


def test_scheme_search_and_etl_status():
    s_resp = client.get("/api/v1/schemes/search", params={"q": "Axis", "limit": 5})
    assert s_resp.status_code == 200
    assert s_resp.json()["total"] > 0

    etl_resp = client.get("/api/v1/etl/status")
    assert etl_resp.status_code == 200
    assert etl_resp.json()["scheme_count"] >= 16409
    assert etl_resp.json()["nav_record_count"] > 0
