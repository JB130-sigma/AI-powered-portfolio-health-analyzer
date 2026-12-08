from datetime import date
import io
from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response, StreamingResponse

from app.auth.security import get_current_user
from app.reports.service import generate_report_csv, generate_report_pdf

router = APIRouter(prefix="/portfolios", tags=["Reports"])


@router.get("/{portfolio_id}/reports/csv")
def export_report_csv(
    portfolio_id: int,
    report_type: str = Query(
        default="summary",
        pattern="^(summary|performance|transactions|risk|health)$",
    ),
    as_of_date: date | None = Query(default=None),
    current_user: dict = Depends(get_current_user),
):
    csv_text, filename = generate_report_csv(
        portfolio_id=portfolio_id,
        user_id=current_user["id"],
        report_type=report_type,
        as_of_date=as_of_date,
    )
    return StreamingResponse(
        io.StringIO(csv_text),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/{portfolio_id}/reports/pdf")
def export_report_pdf(
    portfolio_id: int,
    as_of_date: date | None = Query(default=None),
    current_user: dict = Depends(get_current_user),
):
    pdf_bytes, filename = generate_report_pdf(
        portfolio_id=portfolio_id,
        user_id=current_user["id"],
        as_of_date=as_of_date,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )
