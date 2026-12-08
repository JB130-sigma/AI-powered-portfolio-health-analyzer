from datetime import date
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.advisor.service import (
    ask_portfolio_advisor,
    check_ollama_status,
    generate_portfolio_insights,
)
from app.auth.security import get_current_user

router = APIRouter(tags=["AI Portfolio Advisor"])


class AdvisorChatMessage(BaseModel):
    role: str
    content: str


class AdvisorAskRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000)
    history: list[AdvisorChatMessage] = Field(default_factory=list)


@router.get("/advisor/status")
def advisor_status():
    return check_ollama_status()


@router.post("/portfolios/{portfolio_id}/advisor/ask")
def advisor_ask(
    portfolio_id: int,
    payload: AdvisorAskRequest,
    as_of_date: date | None = Query(default=None),
    current_user: dict = Depends(get_current_user),
):
    return ask_portfolio_advisor(
        portfolio_id=portfolio_id,
        user_id=current_user["id"],
        question=payload.question,
        history=[m.model_dump() for m in payload.history],
        as_of_date=as_of_date,
    )


@router.get("/portfolios/{portfolio_id}/advisor/insights")
def advisor_insights(
    portfolio_id: int,
    as_of_date: date | None = Query(default=None),
    current_user: dict = Depends(get_current_user),
):
    return generate_portfolio_insights(
        portfolio_id=portfolio_id,
        user_id=current_user["id"],
        as_of_date=as_of_date,
    )
