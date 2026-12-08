from datetime import datetime
from decimal import Decimal, InvalidOperation
import pandas as pd
from psycopg2.extras import execute_values

from app.database.connection import db_transaction


def parse_date(value):
    if pd.isna(value) or str(value).strip() in ("", "-", "NaN", "nan"):
        return None
    return datetime.strptime(str(value).strip(), "%d-%b-%Y").date()


def parse_amount(value):
    if pd.isna(value):
        return None
    cleaned = str(value).strip().replace(",", "")
    if cleaned in ("", "-", "NaN", "nan"):
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def clean_str(value) -> str | None:
    if pd.isna(value):
        return None
    cleaned = str(value).strip()
    if cleaned in ("", "-", "NaN", "nan"):
        return None
    return cleaned


def load_scheme_master(csv_path: str) -> int:
    df = pd.read_csv(csv_path)
    df.columns = df.columns.str.replace("\ufeff", "", regex=False).str.strip()

    records = []
    for _, row in df.iterrows():
        records.append(
            (
                int(row["Code"]),
                clean_str(row["AMC"]) or "Unknown AMC",
                clean_str(row["Scheme Name"]) or f"Scheme {int(row['Code'])}",
                clean_str(row["Scheme Type"]),
                clean_str(row["Scheme Category"]),
                clean_str(row["Scheme NAV Name"]),
                parse_amount(row["Scheme Minimum Amount"]),
                parse_date(row["Launch Date"]),
                parse_date(row["Closure Date"]),
                clean_str(row["ISIN Div Payout/ ISIN GrowthISIN Div Reinvestment"]),
            )
        )

    sql = """
    INSERT INTO scheme_master
    (
        scheme_code,
        amc,
        scheme_name,
        scheme_type,
        scheme_category,
        scheme_nav_name,
        minimum_amount,
        launch_date,
        closure_date,
        isin
    )
    VALUES %s
    ON CONFLICT (scheme_code)
    DO UPDATE SET
        amc = EXCLUDED.amc,
        scheme_name = EXCLUDED.scheme_name,
        scheme_type = EXCLUDED.scheme_type,
        scheme_category = EXCLUDED.scheme_category,
        scheme_nav_name = EXCLUDED.scheme_nav_name,
        minimum_amount = EXCLUDED.minimum_amount,
        launch_date = EXCLUDED.launch_date,
        closure_date = EXCLUDED.closure_date,
        isin = EXCLUDED.isin,
        updated_at = CURRENT_TIMESTAMP;
    """

    with db_transaction() as (_, cur):
        execute_values(cur, sql, records, page_size=1000)

    return len(records)
