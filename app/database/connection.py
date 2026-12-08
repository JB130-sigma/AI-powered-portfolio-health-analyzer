from contextlib import contextmanager
import psycopg2
from psycopg2.extras import RealDictCursor
from config import DB_CONFIG


def get_connection():
    """Create and return a PostgreSQL connection using DB_CONFIG."""
    return psycopg2.connect(**DB_CONFIG)


@contextmanager
def db_transaction(dict_cursor: bool = False):
    """Context manager yielding a cursor inside a committed/rolled-back transaction."""
    conn = get_connection()
    cursor_factory = RealDictCursor if dict_cursor else None
    cur = conn.cursor(cursor_factory=cursor_factory)
    try:
        yield conn, cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()
