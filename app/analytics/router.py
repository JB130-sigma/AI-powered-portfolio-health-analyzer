from datetime import date
from fastapi import APIRouter, Depends, Query

from app.analytics.risk import compute_portfolio_risk_analytics
from app.auth.security import get_current_user
from app.health.scorer import compute_portfolio_health

router = APIRouter(prefix="/portfolios", tags=["Risk & Health Analytics"])


@router.get("/{portfolio_id}/analytics/risk")
def get_risk_analytics(
    portfolio_id: int,
    as_of_date: date | None = Query(default=None),
    current_user: dict = Depends(get_current_user),
):
    return compute_portfolio_risk_analytics(portfolio_id, current_user["id"], as_of_date=as_of_date)


@router.get("/{portfolio_id}/analytics/health")
def get_health_score(
    portfolio_id: int,
    as_of_date: date | None = Query(default=None),
    current_user: dict = Depends(get_current_user),
):
    return compute_portfolio_health(portfolio_id, current_user["id"], as_of_date=as_of_date)
