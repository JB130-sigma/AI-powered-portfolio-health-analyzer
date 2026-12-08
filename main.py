import argparse
from collections import Counter
from datetime import date
from pathlib import Path
from time import perf_counter

from app.downloader.downloader import download_nav_file
from app.loader.loader import load_all, save_rejected_records
from app.parser.txt_parser import parse_nav_file
from app.scheduler.recovery import already_imported_today, list_archive_files
from app.utils.logger import save_import_log
from app.validator.validator import validate_records


def process_nav_file(
    file_path: str | Path,
    task_name: str = "NAV_ETL",
    save_rejections: bool = True,
) -> dict:
    """Parse, validate, and idempotently load a single AMFI NAV file."""
    start = perf_counter()
    records: list[dict] = []
    valid: list[dict] = []
    rejected: list[dict] = []
    business_date = None

    try:
        records = parse_nav_file(file_path)
        valid, rejected = validate_records(records)

        if valid:
            date_counts = Counter(r["nav_date"] for r in valid)
            business_date = date_counts.most_common(1)[0][0]

        load_stats = load_all(valid, source_file=str(file_path))
        if save_rejections and rejected:
            save_rejected_records(rejected, task_name=task_name, source_file=str(file_path))

        execution_time = round(perf_counter() - start, 3)
        save_import_log(
            task_name=task_name,
            import_date=date.today(),
            business_date=business_date,
            total=len(records),
            inserted=load_stats["inserted"],
            rejected=len(rejected),
            execution_time=execution_time,
            status="SUCCESS",
        )

        return {
            "file": str(file_path),
            "business_date": business_date,
            "total": len(records),
            "valid": len(valid),
            "rejected": len(rejected),
            **load_stats,
            "execution_seconds": execution_time,
        }
    except Exception as exc:
        execution_time = round(perf_counter() - start, 3)
        save_import_log(
            task_name=task_name,
            import_date=date.today(),
            business_date=business_date,
            total=len(records),
            inserted=0,
            rejected=len(rejected),
            execution_time=execution_time,
            status="FAILED",
            error_message=str(exc),
        )
        raise


def run_etl(force: bool = False, file_path: str | None = None) -> dict | None:
    if not force and file_path is None and already_imported_today():
        print("Today's import already completed.")
        return None

    target_file = Path(file_path) if file_path else download_nav_file()
    result = process_nav_file(target_file, task_name="NAV_ETL")
    print(
        f"SUCCESS | Date={result['business_date']} | Inserted={result['inserted']} | "
        f"Skipped={result['skipped_existing']} | SyncedSchemes={result['synced_schemes']} | "
        f"Rejected={result['rejected']} | Discrepancies={result['discrepancies']}"
    )
    return result


def backfill_archives() -> list[dict]:
    """Idempotently ingest all archived AMFI files in chronological order."""
    results: list[dict] = []
    for archive_file in list_archive_files():
        res = process_nav_file(archive_file, task_name="NAV_BACKFILL", save_rejections=False)
        results.append(res)
        print(
            f"BACKFILL {archive_file.name} | BusinessDate={res['business_date']} | "
            f"Inserted={res['inserted']} | SyncedSchemes={res['synced_schemes']} | "
            f"Rejected={res['rejected']}"
        )
    return results


def main():
    parser = argparse.ArgumentParser(description="AMFI Mutual Fund NAV ETL Runner")
    parser.add_argument("--force", action="store_true", help="Run even if today's ETL already succeeded")
    parser.add_argument("--backfill", action="store_true", help="Backfill all files in data/archive/")
    parser.add_argument("--file", type=str, default=None, help="Ingest a specific local NAVAll.txt file")
    args = parser.parse_args()

    if args.backfill:
        backfill_archives()
    else:
        run_etl(force=args.force, file_path=args.file)


if __name__ == "__main__":
    main()
