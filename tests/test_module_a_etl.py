from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from app.database.connection import get_connection
from app.loader.loader import detect_missing_navs, load_nav_history
from app.parser.txt_parser import parse_nav_file
from app.scheduler.recovery import needs_nav_sync
from app.validator.validator import validate_records
from main import process_nav_file


def test_parse_nav_file_handles_categories_amcs_and_bad_lines(tmp_path: Path):
    sample = tmp_path / "sample_nav.txt"
    sample.write_text(
        "\n".join(
            [
                "Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Plan;Option;Net Asset Value;Date",
                "",
                "Open Ended Schemes(Equity Scheme - Large Cap Fund)",
                "",
                "360 ONE Mutual Fund",
                "154991;INF579M01019;-;360 ONE Focused Equity Fund;Direct Plan;Growth;45.1234;20-Nov-2026",
                "Close Ended Schemes(ELSS)",
                "ASK MUTUAL FUND",
                "154992;-;-;ASK Long Term Equity;Regular Plan;IDCW;0.0000;20-Nov-2026",
                "133404;INF192K01HL7;INF192K01HM5;Truncated Line",
            ]
        ),
        encoding="utf-8",
    )

    records = parse_nav_file(sample)
    assert len(records) == 2
    assert records[0]["scheme_code"] == 154991
    assert records[0]["amc"] == "360 ONE Mutual Fund"
    assert records[0]["scheme_type"] == "Open Ended"
    assert records[0]["fund_category"] == "Equity Scheme - Large Cap Fund"
    assert records[0]["plan"] == "Direct Plan"
    assert records[0]["option_name"] == "Growth"
    assert records[1]["scheme_type"] == "Close Ended"
    assert records[1]["amc"] == "ASK MUTUAL FUND"
    assert records[1]["isin_div_payout"] is None


def test_validate_records_rejects_zero_negative_na_future_and_duplicates():
    ref_today = date(2026, 12, 8)
    future_str = (ref_today + timedelta(days=10)).strftime("%d-%b-%Y")
    raw = [
        {"scheme_code": 1001, "nav": "25.5000", "nav_date": "20-Nov-2026"},
        {"scheme_code": 1001, "nav": "25.5000", "nav_date": "20-Nov-2026"},  # duplicate
        {"scheme_code": 1002, "nav": "0.0000", "nav_date": "20-Nov-2026"},  # zero
        {"scheme_code": 1003, "nav": "-5.10", "nav_date": "20-Nov-2026"},  # negative
        {"scheme_code": 1004, "nav": "N.A.", "nav_date": "20-Nov-2026"},  # N.A.
        {"scheme_code": 1005, "nav": "10.0", "nav_date": future_str},  # future date
        {"scheme_code": -1, "nav": "10.0", "nav_date": "20-Nov-2026"},  # bad code
    ]
    snapshot_before = [dict(r) for r in raw]
    valid, rejected = validate_records(raw, reference_date=ref_today)

    # Pure validation: caller records not mutated
    assert raw == snapshot_before
    assert len(valid) == 1
    assert valid[0]["scheme_code"] == 1001
    assert valid[0]["nav"] == Decimal("25.5000")
    assert len(rejected) == 6


def test_loader_idempotency_scheme_sync_and_immutability():
    test_code = 999901
    test_date = date(2026, 11, 25)
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM nav_discrepancies WHERE scheme_code = %s;", (test_code,))
        cur.execute("DELETE FROM nav_history WHERE scheme_code = %s;", (test_code,))
        cur.execute("DELETE FROM scheme_master WHERE scheme_code = %s;", (test_code,))
        conn.commit()

        rec = [
            {
                "scheme_code": test_code,
                "nav": Decimal("123.4500"),
                "nav_date": test_date,
                "amc": "Test AMC Mutual Fund",
                "scheme_name": "Test Immutability Fund",
                "scheme_type": "Open Ended",
                "fund_category": "Equity Scheme - Large Cap Fund",
                "plan": "Direct Plan",
                "option_name": "Growth",
                "isin_div_payout": "INF999T01011",
                "isin_div_reinvestment": None,
            }
        ]
        res1 = load_nav_history(rec, source_file="test_run_1")
        assert res1["synced_schemes"] == 1
        assert res1["inserted"] == 1
        assert res1["discrepancies"] == 0

        # Re-ingest same date with different NAV -> must NOT overwrite historical NAV, must log discrepancy
        rec_modified = [dict(rec[0], nav=Decimal("125.0000"))]
        res2 = load_nav_history(rec_modified, source_file="test_run_2")
        assert res2["inserted"] == 0
        assert res2["skipped_existing"] == 1
        assert res2["discrepancies"] == 1

        cur.execute(
            "SELECT nav FROM nav_history WHERE scheme_code = %s AND nav_date = %s;",
            (test_code, test_date),
        )
        assert cur.fetchone()[0] == Decimal("123.4500")
    finally:
        cur.execute("DELETE FROM nav_discrepancies WHERE scheme_code = %s;", (test_code,))
        cur.execute("DELETE FROM nav_history WHERE scheme_code = %s;", (test_code,))
        cur.execute("DELETE FROM scheme_master WHERE scheme_code = %s;", (test_code,))
        conn.commit()
        cur.close()
        conn.close()


def test_process_nav_file_logs_failure_without_unbound_error(tmp_path: Path):
    missing_file = tmp_path / "does_not_exist.txt"
    with patch("main.save_import_log") as mock_log:
        try:
            process_nav_file(missing_file, task_name="NAV_ETL_TEST")
            assert False, "Expected FileNotFoundError"
        except FileNotFoundError:
            pass
        assert mock_log.called
        assert mock_log.call_args.kwargs["status"] == "FAILED"
        assert mock_log.call_args.kwargs["business_date"] is None


def test_detect_missing_navs_returns_structured_summary():
    result = detect_missing_navs(date(2026, 9, 11), limit=5)
    assert "missing_count" in result
    assert isinstance(result["sample"], list)


def test_needs_nav_sync_returns_boolean():
    assert isinstance(needs_nav_sync(cooldown_minutes=60), bool)
