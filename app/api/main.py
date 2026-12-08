from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.advisor.router import router as advisor_router
from app.analytics.router import router as analytics_router
from app.api.errors import register_exception_handlers
from app.auth.router import router as auth_router
from app.etl.router import router as etl_router
from app.portfolio.router import router as portfolio_router
from app.reports.router import router as reports_router
from app.schemes.router import router as schemes_router
from config import CORS_ORIGINS


def create_app() -> FastAPI:
    app = FastAPI(
        title="AI-Based Mutual Fund Portfolio Health Analyzer API",
        version="1.0.0",
        description="Financial data, portfolio accounting, risk analytics, health scoring, and grounded AI advisory API.",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)

    @app.get("/health", tags=["System"])
    def healthcheck():
        return {"status": "ok"}

    api_prefix = "/api/v1"
    app.include_router(auth_router, prefix=api_prefix)
    app.include_router(schemes_router, prefix=api_prefix)
    app.include_router(portfolio_router, prefix=api_prefix)
    app.include_router(analytics_router, prefix=api_prefix)
    app.include_router(advisor_router, prefix=api_prefix)
    app.include_router(reports_router, prefix=api_prefix)
    app.include_router(etl_router, prefix=api_prefix)

    dist_dir = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dist_dir.exists():
        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="frontend")

    return app


app = create_app()
