from fastapi import APIRouter, Depends, Query

from app.auth.security import get_current_user
from app.database.connection import get_connection
from app.scheduler.daily_sync import is_etl_running, trigger_etl_safe
from config import AUTO_ETL_ENABLED, ETL_POLL_INTERVAL_MINUTES

router = APIRouter(prefix="/etl", tags=["ETL Pipeline"])


@router.get("/status")
def etl_status():
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("SELECT COUNT(*) FROM scheme_master;")
        scheme_count = cur.fetchone()[0]

        cur.execute(
            "SELECT COUNT(*), MIN(nav_date), MAX(nav_date), COUNT(DISTINCT nav_date) FROM nav_history;"
        )
        nav_count, min_date, max_date, distinct_dates = cur.fetchone()

        cur.execute("SELECT COUNT(*) FROM nav_discrepancies;")
        discrepancy_count = cur.fetchone()[0]

        cur.execute("SELECT COUNT(*) FROM etl_rejected_records;")
        rejected_count = cur.fetchone()[0]

        cur.execute(
            """
            SELECT id, task_name, execution_date, business_date, total_records,
                   inserted_records, rejected_records, execution_seconds, status, error_message
            FROM audit_log
            ORDER BY id DESC
            LIMIT 10;
            """
        )
        recent_runs = [
            {
                "id": r[0],
                "task_name": r[1],
                "execution_date": r[2].isoformat() if r[2] else None,
                "business_date": r[3].isoformat() if r[3] else None,
                "total_records": r[4],
                "inserted_records": r[5],
                "rejected_records": r[6],
                "execution_seconds": float(r[7]) if r[7] is not None else None,
                "status": r[8],
                "error_message": r[9],
            }
            for r in cur.fetchall()
        ]
        return {
            "scheme_count": scheme_count,
            "nav_record_count": nav_count,
            "min_nav_date": min_date.isoformat() if min_date else None,
            "max_nav_date": max_date.isoformat() if max_date else None,
            "distinct_nav_dates": distinct_dates,
            "discrepancy_count": discrepancy_count,
            "rejected_count": rejected_count,
            "auto_etl_enabled": AUTO_ETL_ENABLED,
            "poll_interval_minutes": ETL_POLL_INTERVAL_MINUTES,
            "is_syncing": is_etl_running(),
            "recent_runs": recent_runs,
        }
    finally:
        cur.close()
        conn.close()


@router.post("/run")
def trigger_etl(
    force: bool = Query(default=False),
    _current_user: dict = Depends(get_current_user),
):
    result = trigger_etl_safe(force=force)
    if result is None:
        return {"status": "SKIPPED", "message": "Today's import already completed"}
    return {"status": "SUCCESS", "result": result}
