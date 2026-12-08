from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

MIN_VALID_DATE = date(1990, 1, 1)


def validate_records(
    records: list[dict],
    reference_date: date | None = None,
) -> tuple[list[dict], list[dict]]:
    """
    Validate parsed NAV records without mutating caller inputs.

    Rejects:
    - invalid or non-positive scheme_code
    - non-numeric, NaN/Inf, or non-positive NAV (nav <= 0)
    - unparseable or out-of-range nav_date
    - duplicate (scheme_code, nav_date) pairs within the same batch
    """
    valid_records: list[dict] = []
    rejected_records: list[dict] = []
    seen_keys: set[tuple[int, date]] = set()
    max_valid_date = (reference_date or date.today()) + timedelta(days=1)

    for raw in records:
        record = dict(raw)
        try:
            scheme_code = int(record["scheme_code"])
            if scheme_code <= 0:
                raise ValueError("scheme_code must be positive")

            nav_raw = str(record["nav"]).strip()
            if nav_raw in ("", "-", "N.A.", "NA"):
                raise ValueError(f"missing NAV value: {nav_raw!r}")

            nav = Decimal(nav_raw)
            if not nav.is_finite() or nav <= Decimal("0"):
                raise ValueError(f"NAV must be finite and > 0, got {nav_raw!r}")

            nav_date = datetime.strptime(str(record["nav_date"]).strip(), "%d-%b-%Y").date()
            if nav_date < MIN_VALID_DATE or nav_date > max_valid_date:
                raise ValueError(f"nav_date out of valid range: {nav_date.isoformat()}")

            key = (scheme_code, nav_date)
            if key in seen_keys:
                raise ValueError(f"duplicate (scheme_code, nav_date) in batch: {key}")
            seen_keys.add(key)

            record["scheme_code"] = scheme_code
            record["nav"] = nav
            record["nav_date"] = nav_date
            valid_records.append(record)

        except Exception as exc:
            record["error"] = str(exc)
            rejected_records.append(record)

    return valid_records, rejected_records
