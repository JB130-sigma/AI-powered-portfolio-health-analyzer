from datetime import date
from app.api.errors import NotFoundError
from app.database.connection import get_connection


def search_schemes(
    q: str | None = None,
    category: str | None = None,
    amc: str | None = None,
    scheme_type: str | None = None,
    plan: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> dict:
    conditions = []
    params: list = []

    if q and q.strip():
        term = f"%{q.strip()}%"
        conditions.append(
            "(sm.scheme_name ILIKE %s OR sm.scheme_nav_name ILIKE %s OR CAST(sm.scheme_code AS TEXT) LIKE %s OR sm.isin ILIKE %s)"
        )
        params.extend([term, term, term, term])

    if category:
        conditions.append("sm.scheme_category ILIKE %s")
        params.append(f"%{category.strip()}%")

    if amc:
        conditions.append("sm.amc ILIKE %s")
        params.append(f"%{amc.strip()}%")

    if scheme_type:
        conditions.append("sm.scheme_type ILIKE %s")
        params.append(f"%{scheme_type.strip()}%")

    if plan:
        conditions.append("(sm.plan ILIKE %s OR sm.scheme_nav_name ILIKE %s)")
        params.extend([f"%{plan.strip()}%", f"%{plan.strip()}%"])

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(f"SELECT COUNT(*) FROM scheme_master sm {where_clause};", params)
        total = cur.fetchone()[0]

        query = f"""
        SELECT
            sm.scheme_code,
            sm.amc,
            sm.scheme_name,
            sm.scheme_type,
            sm.scheme_category,
            sm.scheme_nav_name,
            sm.plan,
            sm.option_name,
            sm.isin,
            latest.nav,
            latest.nav_date
        FROM scheme_master sm
        LEFT JOIN LATERAL (
            SELECT nh.nav, nh.nav_date
            FROM nav_history nh
            WHERE nh.scheme_code = sm.scheme_code
            ORDER BY nh.nav_date DESC
            LIMIT 1
        ) latest ON TRUE
        {where_clause}
        ORDER BY (latest.nav_date IS NULL) ASC, latest.nav_date DESC NULLS LAST, sm.scheme_name ASC
        LIMIT %s OFFSET %s;
        """
        cur.execute(query, params + [limit, offset])
        items = [
            {
                "scheme_code": row[0],
                "amc": row[1],
                "scheme_name": row[2],
                "scheme_type": row[3],
                "scheme_category": row[4],
                "scheme_nav_name": row[5],
                "plan": row[6],
                "option_name": row[7],
                "isin": row[8],
                "latest_nav": float(row[9]) if row[9] is not None else None,
                "latest_nav_date": row[10].isoformat() if row[10] else None,
            }
            for row in cur.fetchall()
        ]
        return {"total": total, "limit": limit, "offset": offset, "items": items}
    finally:
        cur.close()
        conn.close()


def get_scheme_detail(scheme_code: int) -> dict:
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT
                sm.scheme_code,
                sm.amc,
                sm.scheme_name,
                sm.scheme_type,
                sm.scheme_category,
                sm.scheme_nav_name,
                sm.minimum_amount,
                sm.launch_date,
                sm.closure_date,
                sm.isin,
                sm.plan,
                sm.option_name,
                sm.isin_div_reinvestment
            FROM scheme_master sm
            WHERE sm.scheme_code = %s;
            """,
            (scheme_code,),
        )
        row = cur.fetchone()
        if not row:
            raise NotFoundError(f"Scheme {scheme_code} not found")

        cur.execute(
            """
            SELECT nav, nav_date
            FROM nav_history
            WHERE scheme_code = %s
            ORDER BY nav_date DESC
            LIMIT 1;
            """,
            (scheme_code,),
        )
        latest = cur.fetchone()

        cur.execute(
            """
            SELECT MIN(nav_date), MAX(nav_date), COUNT(*)
            FROM nav_history
            WHERE scheme_code = %s;
            """,
            (scheme_code,),
        )
        stats = cur.fetchone()

        return {
            "scheme_code": row[0],
            "amc": row[1],
            "scheme_name": row[2],
            "scheme_type": row[3],
            "scheme_category": row[4],
            "scheme_nav_name": row[5],
            "minimum_amount": float(row[6]) if row[6] is not None else None,
            "launch_date": row[7].isoformat() if row[7] else None,
            "closure_date": row[8].isoformat() if row[8] else None,
            "isin": row[9],
            "plan": row[10],
            "option_name": row[11],
            "isin_div_reinvestment": row[12],
            "latest_nav": float(latest[0]) if latest else None,
            "latest_nav_date": latest[1].isoformat() if latest else None,
            "history_start_date": stats[0].isoformat() if stats and stats[0] else None,
            "history_end_date": stats[1].isoformat() if stats and stats[1] else None,
            "history_points": stats[2] if stats else 0,
        }
    finally:
        cur.close()
        conn.close()


def get_scheme_nav_history(
    scheme_code: int,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = 365,
) -> dict:
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("SELECT scheme_code, scheme_name FROM scheme_master WHERE scheme_code = %s;", (scheme_code,))
        scheme = cur.fetchone()
        if not scheme:
            raise NotFoundError(f"Scheme {scheme_code} not found")

        conditions = ["scheme_code = %s"]
        params: list = [scheme_code]
        if start_date:
            conditions.append("nav_date >= %s")
            params.append(start_date)
        if end_date:
            conditions.append("nav_date <= %s")
            params.append(end_date)

        cur.execute(
            f"""
            SELECT nav_date, nav
            FROM nav_history
            WHERE {' AND '.join(conditions)}
            ORDER BY nav_date DESC
            LIMIT %s;
            """,
            params + [limit],
        )
        rows = cur.fetchall()
        points = [{"nav_date": r[0].isoformat(), "nav": float(r[1])} for r in reversed(rows)]
        return {"scheme_code": scheme[0], "scheme_name": scheme[1], "points": points}
    finally:
        cur.close()
        conn.close()


def get_nav_on_or_before_date(scheme_code: int, target_date: date) -> dict:
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("SELECT 1 FROM scheme_master WHERE scheme_code = %s;", (scheme_code,))
        if not cur.fetchone():
            raise NotFoundError(f"Scheme {scheme_code} not found")

        cur.execute(
            """
            SELECT nav, nav_date
            FROM nav_history
            WHERE scheme_code = %s AND nav_date <= %s
            ORDER BY nav_date DESC
            LIMIT 1;
            """,
            (scheme_code, target_date),
        )
        row = cur.fetchone()
        if not row:
            raise NotFoundError(f"No NAV available for scheme {scheme_code} on or before {target_date.isoformat()}")

        return {
            "scheme_code": scheme_code,
            "requested_date": target_date.isoformat(),
            "nav_date": row[1].isoformat(),
            "nav": float(row[0]),
            "exact_match": row[1] == target_date,
        }
    finally:
        cur.close()
        conn.close()


def get_scheme_filter_options() -> dict:
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            "SELECT DISTINCT amc FROM scheme_master WHERE amc IS NOT NULL ORDER BY amc;"
        )
        amcs = [r[0] for r in cur.fetchall()]
        cur.execute(
            "SELECT DISTINCT scheme_category FROM scheme_master WHERE scheme_category IS NOT NULL ORDER BY scheme_category;"
        )
        categories = [r[0] for r in cur.fetchall()]
        return {"amcs": amcs, "categories": categories}
    finally:
        cur.close()
        conn.close()
