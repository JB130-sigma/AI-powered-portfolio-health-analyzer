from app.database.connection import db_transaction


def save_import_log(
    task_name,
    import_date,
    business_date,
    total,
    inserted,
    rejected,
    execution_time,
    status,
    error_message=None,
):
    with db_transaction() as (_, cur):
        cur.execute(
            """
            INSERT INTO audit_log(
                task_name,
                execution_date,
                business_date,
                total_records,
                inserted_records,
                rejected_records,
                execution_seconds,
                status,
                error_message
            )
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s);
            """,
            (
                task_name,
                import_date,
                business_date,
                total,
                inserted,
                rejected,
                execution_time,
                status,
                error_message,
            ),
        )
