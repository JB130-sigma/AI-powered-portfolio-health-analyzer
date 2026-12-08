from datetime import date
from fastapi import APIRouter, Query

from app.schemes.service import (
    get_nav_on_or_before_date,
    get_scheme_detail,
    get_scheme_filter_options,
    get_scheme_nav_history,
    search_schemes,
)

router = APIRouter(prefix="/schemes", tags=["Schemes"])


@router.get("/search")
def search(
    q: str | None = Query(default=None, description="Search by scheme name, code, or ISIN"),
    category: str | None = Query(default=None),
    amc: str | None = Query(default=None),
    scheme_type: str | None = Query(default=None),
    plan: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    return search_schemes(
        q=q,
        category=category,
        amc=amc,
        scheme_type=scheme_type,
        plan=plan,
        limit=limit,
        offset=offset,
    )


@router.get("/meta/filters")
def filter_options():
    return get_scheme_filter_options()


@router.get("/{scheme_code}")
def detail(scheme_code: int):
    return get_scheme_detail(scheme_code)


@router.get("/{scheme_code}/nav-history")
def nav_history(
    scheme_code: int,
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    limit: int = Query(default=365, ge=1, le=5000),
):
    return get_scheme_nav_history(
        scheme_code=scheme_code,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )


@router.get("/{scheme_code}/nav-on-date")
def nav_on_date(scheme_code: int, target_date: date = Query(...)):
    return get_nav_on_or_before_date(scheme_code=scheme_code, target_date=target_date)
