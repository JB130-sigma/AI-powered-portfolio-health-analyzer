from pathlib import Path
from app.database.connection import get_connection

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def run_migrations(migrations_dir: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply pending SQL migrations in lexical order and record them in schema_migrations."""
    conn = get_connection()
    cur = conn.cursor()
    applied_now: list[str] = []

    try:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version VARCHAR PRIMARY KEY,
                applied_at TIMESTAMP WITHOUT TIME ZONE DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        conn.commit()

        cur.execute("SELECT version FROM schema_migrations;")
        already_applied = {row[0] for row in cur.fetchall()}

        sql_files = sorted(migrations_dir.glob("*.sql"))
        for sql_file in sql_files:
            version = sql_file.name
            if version in already_applied:
                continue

            sql = sql_file.read_text(encoding="utf-8")
            cur.execute(sql)
            cur.execute(
                "INSERT INTO schema_migrations (version) VALUES (%s) ON CONFLICT (version) DO NOTHING;",
                (version,),
            )
            conn.commit()
            applied_now.append(version)

        return applied_now
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    applied = run_migrations()
    if applied:
        print("Applied migrations:", ", ".join(applied))
    else:
        print("All migrations are already applied.")
