import re
from pathlib import Path

_CATEGORY_RE = re.compile(
    r"^(Open Ended|Close Ended|Interval Fund)\s+Schemes\((.+)\)$",
    re.IGNORECASE,
)


def _clean_field(value: str) -> str | None:
    cleaned = value.strip()
    if cleaned in ("", "-", "N.A.", "NA"):
        return None
    return cleaned


def parse_nav_file(file_path: str | Path) -> list[dict]:
    """Parse an AMFI NAVAll.txt file into structured scheme + NAV records."""
    records: list[dict] = []
    current_scheme_type: str | None = None
    current_category: str | None = None
    current_amc: str | None = None

    with open(file_path, "r", encoding="utf-8", errors="replace") as file:
        for raw_line in file:
            line = raw_line.strip()
            if not line:
                continue

            if line.startswith("Scheme Code;"):
                continue

            if ";" not in line:
                cat_match = _CATEGORY_RE.match(line)
                if cat_match:
                    current_scheme_type = cat_match.group(1).strip()
                    current_category = cat_match.group(2).strip()
                else:
                    current_amc = line
                continue

            parts = line.split(";")
            if len(parts) != 8:
                continue

            code_str = parts[0].strip()
            if not code_str.isdigit():
                continue

            scheme_name = parts[3].strip()
            plan = _clean_field(parts[4])
            option_name = _clean_field(parts[5])
            isin_primary = _clean_field(parts[1])
            isin_reinvest = _clean_field(parts[2])

            records.append(
                {
                    "scheme_code": int(code_str),
                    "isin_div_payout": isin_primary,
                    "isin_div_reinvestment": isin_reinvest,
                    "scheme_name": scheme_name,
                    "plan": plan,
                    "option_name": option_name,
                    "nav": parts[6].strip(),
                    "nav_date": parts[7].strip(),
                    "amc": current_amc,
                    "fund_category": current_category,
                    "scheme_type": current_scheme_type,
                }
            )

    return records
