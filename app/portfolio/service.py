import csv
import io
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import psycopg2

from app.api.errors import (
    ConflictError,
    DomainValidationError,
    ForbiddenError,
    NotFoundError,
)
from app.database.connection import db_transaction, get_connection

VALID_TX_TYPES = {"PURCHASE", "REDEMPTION", "SIP", "DIVIDEND"}


def _row_to_portfolio(row) -> dict:
    return {
        "id": row[0],
        "user_id": row[1],
        "name": row[2],
        "description": row[3],
        "benchmark_code": row[4],
        "created_at": row[5],
        "updated_at": row[6],
    }


def _row_to_transaction(row) -> dict:
    return {
        "id": row[0],
        "portfolio_id": row[1],
        "scheme_code": row[2],
        "scheme_name": row[3],
        "amc": row[4],
        "scheme_category": row[5],
        "transaction_type": row[6],
        "transaction_date": row[7],
        "nav": row[8],
        "units": row[9],
        "amount": row[10],
        "charges": row[11],
        "notes": row[12],
        "created_at": row[13],
    }


def get_owned_portfolio(portfolio_id: int, user_id: int) -> dict:
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, user_id, name, description, benchmark_code, created_at, updated_at
            FROM portfolios
            WHERE id = %s;
            """,
            (portfolio_id,),
        )
        row = cur.fetchone()
        if not row:
            raise NotFoundError(f"Portfolio {portfolio_id} not found")
        if row[1] != user_id:
            raise ForbiddenError("You do not have permission to access this portfolio")
        return _row_to_portfolio(row)
    finally:
        cur.close()
        conn.close()


def list_portfolios(user_id: int) -> list[dict]:
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, user_id, name, description, benchmark_code, created_at, updated_at
            FROM portfolios
            WHERE user_id = %s
            ORDER BY created_at ASC, id ASC;
            """,
            (user_id,),
        )
        return [_row_to_portfolio(r) for r in cur.fetchall()]
    finally:
        cur.close()
        conn.close()


def create_portfolio(
    user_id: int,
    name: str,
    description: str | None = None,
    benchmark_code: str = "NIFTY_50_PROXY",
) -> dict:
    try:
        with db_transaction() as (_, cur):
            cur.execute(
                """
                INSERT INTO portfolios (user_id, name, description, benchmark_code)
                VALUES (%s, %s, %s, %s)
                RETURNING id, user_id, name, description, benchmark_code, created_at, updated_at;
                """,
                (user_id, name.strip(), description, benchmark_code.strip() or "NIFTY_50_PROXY"),
            )
            return _row_to_portfolio(cur.fetchone())
    except psycopg2.errors.UniqueViolation as exc:
        raise ConflictError("A portfolio with this name already exists") from exc


def update_portfolio(
    portfolio_id: int,
    user_id: int,
    name: str | None = None,
    description: str | None = None,
    benchmark_code: str | None = None,
) -> dict:
    get_owned_portfolio(portfolio_id, user_id)
    try:
        with db_transaction() as (_, cur):
            cur.execute(
                """
                UPDATE portfolios
                SET
                    name = COALESCE(%s, name),
                    description = COALESCE(%s, description),
                    benchmark_code = COALESCE(%s, benchmark_code),
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = %s AND user_id = %s
                RETURNING id, user_id, name, description, benchmark_code, created_at, updated_at;
                """,
                (
                    name.strip() if name else None,
                    description,
                    benchmark_code.strip() if benchmark_code else None,
                    portfolio_id,
                    user_id,
                ),
            )
            return _row_to_portfolio(cur.fetchone())
    except psycopg2.errors.UniqueViolation as exc:
        raise ConflictError("A portfolio with this name already exists") from exc


def delete_portfolio(portfolio_id: int, user_id: int) -> None:
    get_owned_portfolio(portfolio_id, user_id)
    with db_transaction() as (_, cur):
        cur.execute("DELETE FROM portfolios WHERE id = %s AND user_id = %s;", (portfolio_id, user_id))


def _verify_unit_balance_timeline(
    cur,
    portfolio_id: int,
    scheme_code: int,
    extra_tx: tuple[date, str, Decimal] | None = None,
    exclude_tx_id: int | None = None,
) -> None:
    """
    Ensure chronological unit balance for (portfolio_id, scheme_code) never becomes negative.
    DIVIDEND does not alter unit count unless reinvested via PURCHASE/SIP.
    """
    cur.execute(
        """
        SELECT id, transaction_date, transaction_type, units
        FROM transactions
        WHERE portfolio_id = %s AND scheme_code = %s
        ORDER BY transaction_date ASC, id ASC;
        """,
        (portfolio_id, scheme_code),
    )
    events: list[tuple[date, int, str, Decimal]] = []
    for row in cur.fetchall():
        if exclude_tx_id is not None and row[0] == exclude_tx_id:
            continue
        # Purchase/SIP processed before same-day Redemption using order priority 0 vs 1
        order_prio = 1 if row[2] == "REDEMPTION" else 0
        events.append((row[1], order_prio, row[2], Decimal(row[3])))

    if extra_tx is not None:
        tx_date, tx_type, tx_units = extra_tx
        order_prio = 1 if tx_type == "REDEMPTION" else 0
        events.append((tx_date, order_prio, tx_type, tx_units))

    events.sort(key=lambda e: (e[0], e[1]))
    balance = Decimal("0")
    for ev_date, _, ev_type, ev_units in events:
        if ev_type in ("PURCHASE", "SIP"):
            balance += ev_units
        elif ev_type == "REDEMPTION":
            balance -= ev_units
            if balance < Decimal("-0.000001"):
                raise DomainValidationError(
                    f"Insufficient units for scheme {scheme_code} on {ev_date.isoformat()}: "
                    f"redemption would leave balance {balance.quantize(Decimal('0.000001'))}"
                )


def list_transactions(
    portfolio_id: int,
    user_id: int,
    scheme_code: int | None = None,
    transaction_type: str | None = None,
) -> list[dict]:
    get_owned_portfolio(portfolio_id, user_id)
    conditions = ["t.portfolio_id = %s"]
    params: list = [portfolio_id]

    if scheme_code is not None:
        conditions.append("t.scheme_code = %s")
        params.append(scheme_code)
    if transaction_type is not None:
        conditions.append("t.transaction_type = %s")
        params.append(transaction_type)

    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            f"""
            SELECT
                t.id,
                t.portfolio_id,
                t.scheme_code,
                sm.scheme_name,
                sm.amc,
                sm.scheme_category,
                t.transaction_type,
                t.transaction_date,
                t.nav,
                t.units,
                t.amount,
                t.charges,
                t.notes,
                t.created_at
            FROM transactions t
            JOIN scheme_master sm ON sm.scheme_code = t.scheme_code
            WHERE {' AND '.join(conditions)}
            ORDER BY t.transaction_date DESC, t.id DESC;
            """,
            params,
        )
        return [_row_to_transaction(r) for r in cur.fetchall()]
    finally:
        cur.close()
        conn.close()


def add_transaction(
    portfolio_id: int,
    user_id: int,
    scheme_code: int,
    transaction_type: str,
    transaction_date: date,
    nav: Decimal,
    units: Decimal,
    amount: Decimal,
    charges: Decimal = Decimal("0"),
    notes: str | None = None,
) -> dict:
    get_owned_portfolio(portfolio_id, user_id)

    with db_transaction() as (_, cur):
        cur.execute("SELECT 1 FROM scheme_master WHERE scheme_code = %s;", (scheme_code,))
        if not cur.fetchone():
            raise NotFoundError(f"Scheme {scheme_code} not found in scheme_master")

        if transaction_type == "REDEMPTION":
            _verify_unit_balance_timeline(
                cur,
                portfolio_id=portfolio_id,
                scheme_code=scheme_code,
                extra_tx=(transaction_date, transaction_type, units),
            )

        cur.execute(
            """
            INSERT INTO transactions (
                portfolio_id, scheme_code, transaction_type, transaction_date,
                nav, units, amount, charges, notes
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id;
            """,
            (
                portfolio_id,
                scheme_code,
                transaction_type,
                transaction_date,
                nav,
                units,
                amount,
                charges,
                notes,
            ),
        )
        tx_id = cur.fetchone()[0]

        cur.execute(
            """
            SELECT
                t.id, t.portfolio_id, t.scheme_code, sm.scheme_name, sm.amc, sm.scheme_category,
                t.transaction_type, t.transaction_date, t.nav, t.units, t.amount, t.charges,
                t.notes, t.created_at
            FROM transactions t
            JOIN scheme_master sm ON sm.scheme_code = t.scheme_code
            WHERE t.id = %s;
            """,
            (tx_id,),
        )
        return _row_to_transaction(cur.fetchone())


def delete_transaction(portfolio_id: int, user_id: int, tx_id: int) -> None:
    get_owned_portfolio(portfolio_id, user_id)

    with db_transaction() as (_, cur):
        cur.execute(
            "SELECT scheme_code, transaction_type FROM transactions WHERE id = %s AND portfolio_id = %s;",
            (tx_id, portfolio_id),
        )
        row = cur.fetchone()
        if not row:
            raise NotFoundError(f"Transaction {tx_id} not found in portfolio {portfolio_id}")

        scheme_code, tx_type = row
        if tx_type in ("PURCHASE", "SIP"):
            _verify_unit_balance_timeline(
                cur,
                portfolio_id=portfolio_id,
                scheme_code=scheme_code,
                exclude_tx_id=tx_id,
            )

        cur.execute("DELETE FROM transactions WHERE id = %s AND portfolio_id = %s;", (tx_id, portfolio_id))


def import_transactions_csv(portfolio_id: int, user_id: int, csv_bytes: bytes) -> dict:
    """
    Import transactions from CSV.
    Required columns: scheme_code, transaction_type, transaction_date, nav, units, amount
    Optional columns: charges, notes
    Skips exact duplicate transactions already stored in the portfolio.
    """
    get_owned_portfolio(portfolio_id, user_id)
    text = csv_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise DomainValidationError("Empty CSV file")

    required_cols = {"scheme_code", "transaction_type", "transaction_date", "nav", "units", "amount"}
    normalized_fields = {f.strip().lower(): f for f in reader.fieldnames if f}
    missing_cols = required_cols - set(normalized_fields.keys())
    if missing_cols:
        raise DomainValidationError(f"CSV missing required columns: {sorted(missing_cols)}")

    def get_col(row: dict, name: str) -> str:
        raw_key = normalized_fields.get(name)
        return (row.get(raw_key) or "").strip() if raw_key else ""

    parsed_rows = []
    errors = []

    for idx, row in enumerate(reader, start=2):
        try:
            scheme_code = int(get_col(row, "scheme_code"))
            tx_type = get_col(row, "transaction_type").upper()
            if tx_type not in VALID_TX_TYPES:
                raise ValueError(f"Invalid transaction_type {tx_type!r}")
            tx_date_str = get_col(row, "transaction_date")
            tx_date = datetime.strptime(tx_date_str, "%Y-%m-%d").date()
            if tx_date > date.today():
                raise ValueError("transaction_date cannot be in the future")
            nav = Decimal(get_col(row, "nav"))
            units = Decimal(get_col(row, "units"))
            amount = Decimal(get_col(row, "amount"))
            charges_str = get_col(row, "charges")
            charges = Decimal(charges_str) if charges_str else Decimal("0")
            notes = get_col(row, "notes") or None

            if nav <= 0 or units <= 0 or amount <= 0 or charges < 0:
                raise ValueError("nav, units, amount must be > 0 and charges >= 0")

            parsed_rows.append(
                {
                    "row_num": idx,
                    "scheme_code": scheme_code,
                    "transaction_type": tx_type,
                    "transaction_date": tx_date,
                    "nav": nav.quantize(Decimal("0.000001")),
                    "units": units.quantize(Decimal("0.000001")),
                    "amount": amount.quantize(Decimal("0.01")),
                    "charges": charges.quantize(Decimal("0.01")),
                    "notes": notes,
                }
            )
        except (ValueError, InvalidOperation) as exc:
            errors.append({"row": idx, "error": str(exc)})

    if errors:
        raise DomainValidationError(f"CSV validation failed on {len(errors)} row(s): {errors[:5]}")

    imported = 0
    skipped_duplicates = 0

    with db_transaction() as (_, cur):
        codes = list({r["scheme_code"] for r in parsed_rows})
        if codes:
            cur.execute("SELECT scheme_code FROM scheme_master WHERE scheme_code = ANY(%s);", (codes,))
            existing_schemes = {r[0] for r in cur.fetchall()}
            unknown = sorted(set(codes) - existing_schemes)
            if unknown:
                raise DomainValidationError(f"Unknown scheme_code(s): {unknown[:10]}")

        # Sort chronologically so redemptions after purchases in same CSV succeed cleanly
        parsed_rows.sort(
            key=lambda r: (r["transaction_date"], 1 if r["transaction_type"] == "REDEMPTION" else 0)
        )

        seen_in_csv: set[tuple] = set()
        for r in parsed_rows:
            sig = (
                r["scheme_code"],
                r["transaction_type"],
                r["transaction_date"],
                r["nav"],
                r["units"],
                r["amount"],
            )
            if sig in seen_in_csv:
                skipped_duplicates += 1
                continue
            seen_in_csv.add(sig)

            cur.execute(
                """
                SELECT 1 FROM transactions
                WHERE portfolio_id = %s
                  AND scheme_code = %s
                  AND transaction_type = %s
                  AND transaction_date = %s
                  AND nav = %s
                  AND units = %s
                  AND amount = %s
                LIMIT 1;
                """,
                (portfolio_id, *sig),
            )
            if cur.fetchone():
                skipped_duplicates += 1
                continue

            if r["transaction_type"] == "REDEMPTION":
                _verify_unit_balance_timeline(
                    cur,
                    portfolio_id=portfolio_id,
                    scheme_code=r["scheme_code"],
                    extra_tx=(r["transaction_date"], r["transaction_type"], r["units"]),
                )

            cur.execute(
                """
                INSERT INTO transactions (
                    portfolio_id, scheme_code, transaction_type, transaction_date,
                    nav, units, amount, charges, notes
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
                """,
                (
                    portfolio_id,
                    r["scheme_code"],
                    r["transaction_type"],
                    r["transaction_date"],
                    r["nav"],
                    r["units"],
                    r["amount"],
                    r["charges"],
                    r["notes"],
                ),
            )
            imported += 1

    return {"imported": imported, "skipped_duplicates": skipped_duplicates}


def export_transactions_csv(portfolio_id: int, user_id: int) -> str:
    txs = list_transactions(portfolio_id, user_id)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "id",
            "scheme_code",
            "scheme_name",
            "amc",
            "scheme_category",
            "transaction_type",
            "transaction_date",
            "nav",
            "units",
            "amount",
            "charges",
            "notes",
        ]
    )
    for t in reversed(txs):
        writer.writerow(
            [
                t["id"],
                t["scheme_code"],
                t["scheme_name"],
                t["amc"],
                t["scheme_category"],
                t["transaction_type"],
                t["transaction_date"].isoformat(),
                str(t["nav"]),
                str(t["units"]),
                str(t["amount"]),
                str(t["charges"]),
                t["notes"] or "",
            ]
        )
    return output.getvalue()
