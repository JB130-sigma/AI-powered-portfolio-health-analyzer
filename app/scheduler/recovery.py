from datetime import date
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


def list_archive_files(archive_dir: str | Path = ARCHIVE_FOLDER) -> list[Path]:
    """Return archived NAV_*.txt files sorted chronologically by filename."""
    path = Path(archive_dir)
    if not path.exists():
        return []
    return sorted(path.glob("NAV_*.txt"))
