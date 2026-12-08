import uuid
from unittest.mock import patch
from fastapi.testclient import TestClient

from app.api.main import app
from app.database.connection import get_connection

client = TestClient(app)


def test_advisor_and_reports_end_to_end():
    email = f"adv_{uuid.uuid4().hex[:10]}@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Advisor Tester", "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT nh.scheme_code, MIN(nh.nav_date)
            FROM nav_history nh
            GROUP BY nh.scheme_code
            HAVING COUNT(*) >= 10
            LIMIT 1;
            """
        )
        sc, min_dt = cur.fetchone()
        cur.execute(
            "SELECT nav FROM nav_history WHERE scheme_code = %s AND nav_date = %s;",
            (sc, min_dt),
        )
        nav_val = float(cur.fetchone()[0])

        pid = client.post("/api/v1/portfolios", json={"name": "Advisory Test"}, headers=headers).json()["id"]
        client.post(
            f"/api/v1/portfolios/{pid}/transactions",
            json={
                "scheme_code": sc,
                "transaction_type": "PURCHASE",
                "transaction_date": min_dt.isoformat(),
                "nav": nav_val,
                "units": 100.0,
                "amount": round(nav_val * 100.0, 2),
            },
            headers=headers,
        )

        # Test Ollama mocked path (grounded prompt contains real metrics)
        with patch("app.advisor.service.requests.post") as mock_post:
            mock_post.return_value.raise_for_status = lambda: None
            mock_post.return_value.json.return_value = {
                "message": {"content": "Your portfolio holds 1 scheme with concentration risk."}
            }
            ask_resp = client.post(
                f"/api/v1/portfolios/{pid}/advisor/ask",
                json={"question": "Why is my health score low?"},
                headers=headers,
            )
            assert ask_resp.status_code == 200
            data = ask_resp.json()
            assert data["source"] == "ollama"
            assert "disclaimer" in data["answer"].lower()
            sent_payload = mock_post.call_args.kwargs["json"]["messages"][0]["content"]
            assert "STRUCTURED_PORTFOLIO_CONTEXT" in sent_payload

        # Test fallback path when Ollama is unreachable
        with patch("app.advisor.service.requests.post", side_effect=ConnectionError("offline")):
            fb_resp = client.get(f"/api/v1/portfolios/{pid}/advisor/insights", headers=headers)
            assert fb_resp.status_code == 200
            assert fb_resp.json()["source"] == "deterministic_fallback"
            assert "disclaimer" in fb_resp.json()["answer"].lower()

        # Test all 5 CSV report types + PDF export
        for rtype in ("summary", "performance", "transactions", "risk", "health"):
            csv_resp = client.get(
                f"/api/v1/portfolios/{pid}/reports/csv",
                params={"report_type": rtype},
                headers=headers,
            )
            assert csv_resp.status_code == 200
            assert "text/csv" in csv_resp.headers["content-type"]

        pdf_resp = client.get(f"/api/v1/portfolios/{pid}/reports/pdf", headers=headers)
        assert pdf_resp.status_code == 200
        assert pdf_resp.headers["content-type"] == "application/pdf"
        assert pdf_resp.content.startswith(b"%PDF")
    finally:
        cur.execute("DELETE FROM users WHERE email = %s;", (email,))
        conn.commit()
        cur.close()
        conn.close()
