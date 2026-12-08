from datetime import date
import io
from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from fastapi.responses import StreamingResponse

from app.auth.security import get_current_user
from app.portfolio.engine import (
    compute_portfolio_history,
    compute_portfolio_valuation,
    compute_user_overview,
)
from app.portfolio.schemas import (
    PortfolioCreateRequest,
    PortfolioResponse,
    PortfolioUpdateRequest,
    TransactionCreateRequest,
    TransactionResponse,
)
from app.portfolio.service import (
    add_transaction,
    create_portfolio,
    delete_portfolio,
    delete_transaction,
    export_transactions_csv,
    get_owned_portfolio,
    import_transactions_csv,
    list_portfolios,
    list_transactions,
    update_portfolio,
)

router = APIRouter(prefix="/portfolios", tags=["Portfolios & Transactions"])


@router.get("", response_model=list[PortfolioResponse])
def get_my_portfolios(current_user: dict = Depends(get_current_user)):
    return list_portfolios(current_user["id"])


@router.post("", response_model=PortfolioResponse, status_code=status.HTTP_201_CREATED)
def create_my_portfolio(
    payload: PortfolioCreateRequest,
    current_user: dict = Depends(get_current_user),
):
    return create_portfolio(
        user_id=current_user["id"],
        name=payload.name,
        description=payload.description,
        benchmark_code=payload.benchmark_code,
    )


@router.get("/overview")
def get_overview(
    as_of_date: date | None = Query(default=None),
    current_user: dict = Depends(get_current_user),
):
    return compute_user_overview(current_user["id"], as_of_date=as_of_date)


@router.get("/{portfolio_id}", response_model=PortfolioResponse)
def get_portfolio(portfolio_id: int, current_user: dict = Depends(get_current_user)):
    return get_owned_portfolio(portfolio_id, current_user["id"])


@router.get("/{portfolio_id}/summary")
def get_portfolio_summary(
    portfolio_id: int,
    as_of_date: date | None = Query(default=None),
    current_user: dict = Depends(get_current_user),
):
    return compute_portfolio_valuation(portfolio_id, current_user["id"], as_of_date=as_of_date)


@router.get("/{portfolio_id}/valuation-history")
def get_portfolio_valuation_history(
    portfolio_id: int,
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    current_user: dict = Depends(get_current_user),
):
    return compute_portfolio_history(
        portfolio_id,
        current_user["id"],
        start_date=start_date,
        end_date=end_date,
    )


@router.put("/{portfolio_id}", response_model=PortfolioResponse)
def update_my_portfolio(
    portfolio_id: int,
    payload: PortfolioUpdateRequest,
    current_user: dict = Depends(get_current_user),
):
    return update_portfolio(
        portfolio_id=portfolio_id,
        user_id=current_user["id"],
        name=payload.name,
        description=payload.description,
        benchmark_code=payload.benchmark_code,
    )


@router.delete("/{portfolio_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_portfolio(portfolio_id: int, current_user: dict = Depends(get_current_user)):
    delete_portfolio(portfolio_id, current_user["id"])


@router.get("/{portfolio_id}/transactions", response_model=list[TransactionResponse])
def get_portfolio_transactions(
    portfolio_id: int,
    scheme_code: int | None = Query(default=None),
    transaction_type: str | None = Query(default=None),
    current_user: dict = Depends(get_current_user),
):
    return list_transactions(
        portfolio_id=portfolio_id,
        user_id=current_user["id"],
        scheme_code=scheme_code,
        transaction_type=transaction_type,
    )


@router.post(
    "/{portfolio_id}/transactions",
    response_model=TransactionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_portfolio_transaction(
    portfolio_id: int,
    payload: TransactionCreateRequest,
    current_user: dict = Depends(get_current_user),
):
    return add_transaction(
        portfolio_id=portfolio_id,
        user_id=current_user["id"],
        scheme_code=payload.scheme_code,
        transaction_type=payload.transaction_type,
        transaction_date=payload.transaction_date,
        nav=payload.nav,
        units=payload.units,
        amount=payload.amount,
        charges=payload.charges,
        notes=payload.notes,
    )


@router.delete("/{portfolio_id}/transactions/{tx_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_portfolio_transaction(
    portfolio_id: int,
    tx_id: int,
    current_user: dict = Depends(get_current_user),
):
    delete_transaction(portfolio_id=portfolio_id, user_id=current_user["id"], tx_id=tx_id)


@router.post("/{portfolio_id}/transactions/import-csv")
async def import_csv(
    portfolio_id: int,
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
):
    content = await file.read()
    return import_transactions_csv(portfolio_id, current_user["id"], content)


@router.get("/{portfolio_id}/transactions/export-csv")
def export_csv(portfolio_id: int, current_user: dict = Depends(get_current_user)):
    csv_text = export_transactions_csv(portfolio_id, current_user["id"])
    return StreamingResponse(
        io.StringIO(csv_text),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=portfolio_{portfolio_id}_transactions.csv"},
    )
