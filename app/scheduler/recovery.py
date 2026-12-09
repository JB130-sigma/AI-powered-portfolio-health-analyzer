from datetime import date, datetime, timedelta
from pathlib import Path
from app.database.connection import get_connection
from config import ARCHIVE_FOLDER


def already_imported_today(task_name: str = "NAV_ETL") -> bool:
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT status
            FROM audit_log
            WHERE execution_date = %s
              AND task_name = %s
              AND status = 'SUCCESS'
            ORDER BY id DESC
            LIMIT 1;
            """,
            (date.today(), task_name),
        )
        return cur.fetchone() is not None
    finally:
        cur.close()
        conn.close()


def needs_nav_sync(cooldown_minutes: int = 60, task_name: str = "NAV_ETL") -> bool:
    """
    Determine whether the automatic scheduler should sync NAVs from AMFI now.

    - Returns False if today's business_date (>= date.today()) is already logged as SUCCESS.
    - Otherwise returns True if no successful run happened within cooldown_minutes,
      allowing morning pre-market runs to re-check after AMFI's evening NAV publication.
    """
    conn = get_connection()
    cur = conn.cursor()
    try:
        today = date.today()
        cur.execute(
            """
            SELECT business_date, created_at
            FROM audit_log
            WHERE execution_date = %s
              AND task_name = %s
              AND status = 'SUCCESS'
            ORDER BY id DESC
            LIMIT 1;
            """,
            (today, task_name),
        )
        row = cur.fetchone()
        if not row:
            return True

        last_business_date, last_created_at = row
        if last_business_date is not None and last_business_date >= today:
            return False

        if last_created_at is None:
            return True
        return datetime.now() - last_created_at >= timedelta(minutes=cooldown_minutes)
    finally:
        cur.close()
        conn.close()


def list_archive_files(archive_dir: str | Path = ARCHIVE_FOLDER) -> list[Path]:
    """Return archived NAV_*.txt files sorted chronologically by filename."""
    path = Path(archive_dir)
    if not path.exists():
        return []
    return sorted(path.glob("NAV_*.txt"))
