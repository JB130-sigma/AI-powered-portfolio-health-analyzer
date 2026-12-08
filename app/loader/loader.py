from datetime import date
from psycopg2.extras import execute_values
from app.database.connection import db_transaction, get_connection


def _build_scheme_nav_name(record: dict) -> str:
    parts = [record.get("scheme_name") or f"Scheme {record['scheme_code']}"]
    if record.get("plan"):
        parts.append(record["plan"])
    if record.get("option_name"):
        parts.append(record["option_name"])
    return " - ".join(parts)


def sync_missing_schemes(cur, records: list[dict]) -> int:
    """
    Ensure every scheme_code in records exists in scheme_master before NAV insert.
    Enriches NULL metadata columns on existing rows without overwriting CSV master fields.
    """
    if not records:
        return 0

    by_code: dict[int, dict] = {}
    for r in records:
        code = int(r["scheme_code"])
        if code not in by_code:
            by_code[code] = r

    codes = list(by_code.keys())
    cur.execute("SELECT scheme_code FROM scheme_master WHERE scheme_code = ANY(%s);", (codes,))
    existing_codes = {row[0] for row in cur.fetchall()}

    missing_rows = []
    for code, r in by_code.items():
        if code not in existing_codes:
            missing_rows.append(
                (
                    code,
                    r.get("amc") or "Unknown AMC",
                    r.get("scheme_name") or f"Scheme {code}",
                    r.get("scheme_type"),
                    r.get("fund_category"),
                    _build_scheme_nav_name(r),
                    r.get("isin_div_payout"),
                    r.get("plan"),
                    r.get("option_name"),
                    r.get("isin_div_reinvestment"),
                )
            )

    if missing_rows:
        insert_scheme_sql = """
        INSERT INTO scheme_master (
            scheme_code,
            amc,
            scheme_name,
            scheme_type,
            scheme_category,
            scheme_nav_name,
            isin,
            plan,
            option_name,
            isin_div_reinvestment
        )
        VALUES %s
        ON CONFLICT (scheme_code) DO NOTHING;
        """
        execute_values(cur, insert_scheme_sql, missing_rows, page_size=1000)

    # Non-destructively fill plan / option_name / isin_div_reinvestment when currently NULL
    enrich_rows = [
        (
            code,
            r.get("plan"),
            r.get("option_name"),
            r.get("isin_div_reinvestment"),
        )
        for code, r in by_code.items()
        if r.get("plan") or r.get("option_name") or r.get("isin_div_reinvestment")
    ]
    if enrich_rows:
        enrich_sql = """
        UPDATE scheme_master AS sm
        SET
            plan = COALESCE(sm.plan, v.plan),
            option_name = COALESCE(sm.option_name, v.option_name),
            isin_div_reinvestment = COALESCE(sm.isin_div_reinvestment, v.isin_div_reinvestment),
            updated_at = CURRENT_TIMESTAMP
        FROM (VALUES %s) AS v(scheme_code, plan, option_name, isin_div_reinvestment)
        WHERE sm.scheme_code = v.scheme_code
          AND (
              (sm.plan IS NULL AND v.plan IS NOT NULL)
              OR (sm.option_name IS NULL AND v.option_name IS NOT NULL)
              OR (sm.isin_div_reinvestment IS NULL AND v.isin_div_reinvestment IS NOT NULL)
          );
        """
        execute_values(cur, enrich_sql, enrich_rows, page_size=1000)

    return len(missing_rows)


def load_nav_history(records: list[dict], source_file: str | None = None) -> dict:
    """
    Idempotently insert NAV records into nav_history without overwriting existing history.
    Detects and logs any conflicting NAV values for existing (scheme_code, nav_date) pairs.
    """
    if not records:
        return {"synced_schemes": 0, "inserted": 0, "skipped_existing": 0, "discrepancies": 0}

    nav_data = [(r["scheme_code"], r["nav"], r["nav_date"]) for r in records]

    with db_transaction() as (_, cur):
        synced_schemes = sync_missing_schemes(cur, records)

        # Log discrepancies where incoming NAV differs from already stored historical NAV
        discrepancy_rows = [(r["scheme_code"], r["nav"], r["nav_date"], source_file) for r in records]
        discrepancy_sql = """
        INSERT INTO nav_discrepancies (
            scheme_code,
            nav_date,
            existing_nav,
            incoming_nav,
            source_file
        )
        SELECT
            v.scheme_code,
            v.nav_date,
            nh.nav,
            v.nav,
            v.source_file
        FROM (VALUES %s) AS v(scheme_code, nav, nav_date, source_file)
        JOIN nav_history AS nh
          ON nh.scheme_code = v.scheme_code
         AND nh.nav_date = v.nav_date
        WHERE nh.nav <> v.nav;
        """
        execute_values(cur, discrepancy_sql, discrepancy_rows, page_size=1000)
        discrepancies = cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0

        insert_sql = """
        INSERT INTO nav_history (
            scheme_code,
            nav,
            nav_date
        )
        VALUES %s
        ON CONFLICT (scheme_code, nav_date) DO NOTHING
        RETURNING id;
        """
        inserted_ids = execute_values(cur, insert_sql, nav_data, page_size=1000, fetch=True)
        inserted_count = len(inserted_ids)

    return {
        "synced_schemes": synced_schemes,
        "inserted": inserted_count,
        "skipped_existing": len(nav_data) - inserted_count,
        "discrepancies": discrepancies,
    }


def save_rejected_records(
    rejected: list[dict],
    task_name: str = "NAV_ETL",
    source_file: str | None = None,
) -> int:
    """Persist rejected ETL records for auditability."""
    if not rejected:
        return 0

    rows = []
    for r in rejected:
        raw_code = r.get("scheme_code")
        try:
            code_val = int(raw_code) if raw_code is not None else None
        except (ValueError, TypeError):
            code_val = None
        rows.append(
            (
                task_name,
                code_val,
                str(r.get("nav"))[:100] if r.get("nav") is not None else None,
                str(r.get("nav_date"))[:50] if r.get("nav_date") is not None else None,
                str(r.get("error") or "Validation failed"),
                source_file,
            )
        )

    sql = """
    INSERT INTO etl_rejected_records (
        task_name,
        scheme_code,
        raw_nav,
        raw_nav_date,
        reason,
        source_file
    )
    VALUES %s;
    """
    with db_transaction() as (_, cur):
        execute_values(cur, sql, rows, page_size=1000)

    return len(rows)


def detect_missing_navs(business_date: date, limit: int = 50) -> dict:
    """Find open/active schemes in scheme_master that have no NAV entry for business_date."""
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT COUNT(*)
            FROM scheme_master sm
            LEFT JOIN nav_history nh
              ON nh.scheme_code = sm.scheme_code AND nh.nav_date = %s
            WHERE sm.closure_date IS NULL
              AND nh.id IS NULL;
            """,
            (business_date,),
        )
        missing_count = cur.fetchone()[0]

        cur.execute(
            """
            SELECT sm.scheme_code, sm.scheme_name, sm.amc
            FROM scheme_master sm
            LEFT JOIN nav_history nh
              ON nh.scheme_code = sm.scheme_code AND nh.nav_date = %s
            WHERE sm.closure_date IS NULL
              AND nh.id IS NULL
            ORDER BY sm.scheme_code
            LIMIT %s;
            """,
            (business_date, limit),
        )
        sample = [
            {"scheme_code": row[0], "scheme_name": row[1], "amc": row[2]}
            for row in cur.fetchall()
        ]
        return {"business_date": business_date, "missing_count": missing_count, "sample": sample}
    finally:
        cur.close()
        conn.close()


def load_all(records: list[dict], source_file: str | None = None) -> dict:
    return load_nav_history(records, source_file=source_file)
