from datetime import date
from time import perf_counter

from app.loader.csv_loader import load_scheme_master
from app.utils.logger import save_import_log

CSV_PATH = "data/master/SchemeData3008262127SS.csv"


def run_scheme_master_etl(csv_path: str = CSV_PATH) -> int:
    start = perf_counter()
    total = 0

    try:
        total = load_scheme_master(csv_path)
        execution_time = round(perf_counter() - start, 3)

        save_import_log(
            task_name="SCHEME_MASTER_LOAD",
            import_date=date.today(),
            business_date=None,
            total=total,
            inserted=total,
            rejected=0,
            execution_time=execution_time,
            status="SUCCESS",
            error_message=None,
        )

        print(f"Loaded {total} schemes.")
        return total

    except Exception as exc:
        execution_time = round(perf_counter() - start, 3)

        save_import_log(
            task_name="SCHEME_MASTER_LOAD",
            import_date=date.today(),
            business_date=None,
            total=total,
            inserted=0,
            rejected=0,
            execution_time=execution_time,
            status="FAILED",
            error_message=str(exc),
        )
        raise


if __name__ == "__main__":
    run_scheme_master_etl()
