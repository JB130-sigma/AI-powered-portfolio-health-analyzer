import logging
import threading

from app.scheduler.recovery import needs_nav_sync
from config import AUTO_ETL_ENABLED, ETL_POLL_INTERVAL_MINUTES
from main import run_etl

logger = logging.getLogger("nav_daily_sync")

_etl_lock = threading.Lock()
_stop_event = threading.Event()
_worker_thread: threading.Thread | None = None


def is_etl_running() -> bool:
    return _etl_lock.locked()


def trigger_etl_safe(force: bool = False) -> dict | None:
    """Run AMFI NAV ETL under a process-wide lock so scheduled and manual runs never overlap."""
    with _etl_lock:
        return run_etl(force=force)


def _scheduler_loop(interval_minutes: int) -> None:
    # Brief initial delay so FastAPI startup completes immediately
    if _stop_event.wait(timeout=3):
        return

    while not _stop_event.is_set():
        try:
            if needs_nav_sync(cooldown_minutes=interval_minutes):
                logger.info("Starting automatic daily AMFI NAV sync...")
                with _etl_lock:
                    res = run_etl(force=True)
                if res:
                    logger.info(
                        "Daily NAV sync finished: business_date=%s inserted=%s skipped=%s",
                        res.get("business_date"),
                        res.get("inserted"),
                        res.get("skipped_existing"),
                    )
        except Exception as exc:
            logger.warning("Automatic daily NAV sync failed (will retry next cycle): %s", exc)

        if _stop_event.wait(timeout=interval_minutes * 60):
            break


def start_daily_nav_scheduler() -> None:
    global _worker_thread
    if not AUTO_ETL_ENABLED:
        logger.info("AUTO_ETL_ENABLED is false; background daily NAV sync is disabled.")
        return
    if _worker_thread is not None and _worker_thread.is_alive():
        return

    _stop_event.clear()
    _worker_thread = threading.Thread(
        target=_scheduler_loop,
        args=(ETL_POLL_INTERVAL_MINUTES,),
        name="daily-nav-etl-sync",
        daemon=True,
    )
    _worker_thread.start()


def stop_daily_nav_scheduler() -> None:
    _stop_event.set()
    if _worker_thread is not None and _worker_thread.is_alive():
        _worker_thread.join(timeout=2)
