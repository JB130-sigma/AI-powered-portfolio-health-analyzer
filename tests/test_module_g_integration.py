from fastapi.testclient import TestClient

from app.api.main import create_app


def test_dashboard_and_openapi_integration():
    test_app = create_app()
    client = TestClient(test_app)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    docs = client.get("/docs")
    assert docs.status_code == 200

    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    for required_path in (
        "/api/v1/auth/register",
        "/api/v1/auth/login",
        "/api/v1/schemes/search",
        "/api/v1/portfolios/overview",
        "/api/v1/portfolios/{portfolio_id}/summary",
        "/api/v1/portfolios/{portfolio_id}/analytics/risk",
        "/api/v1/portfolios/{portfolio_id}/analytics/health",
        "/api/v1/portfolios/{portfolio_id}/advisor/ask",
        "/api/v1/portfolios/{portfolio_id}/reports/pdf",
        "/api/v1/portfolios/{portfolio_id}/reports/csv",
        "/api/v1/etl/status",
    ):
        assert required_path in paths

    # Verify built frontend SPA is served at root
    root_resp = client.get("/")
    assert root_resp.status_code == 200
    assert "Portfolio healthAnalyzer" in root_resp.text
