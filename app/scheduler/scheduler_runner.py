import asyncio
import signal

from sqlalchemy import text

from app.database.connection import engine
from app.scheduler.scheduler_service import (
    start_scheduler,
    scheduler,
    stop_scheduler_gracefully,
)


SCHEDULER_LOCK_ID = 847291036
WATCHDOG_INTERVAL_SECONDS = 10


def _check_lock_connection(connection):
    result = connection.execute(text("SELECT 1")).scalar_one()

    if result != 1:
        raise RuntimeError("Unexpected database health check result.")


async def _run_lock_health_check(connection):
    worker = asyncio.create_task(
        asyncio.to_thread(_check_lock_connection, connection)
    )

    try:
        return await asyncio.shield(worker)

    except asyncio.CancelledError as cancellation:
        # Wait until the database thread stops using the connection.
        # Repeated cancellation must not interrupt this cleanup.
        while not worker.done():
            try:
                await asyncio.shield(worker)
            except asyncio.CancelledError:
                continue
            except Exception:
                break

        # Retrieve any worker exception without masking cancellation.
        try:
            worker.result()
        except Exception as error:
            print(
                "[SkyAlert AI] Database health check failed "
                f"during cancellation: {error}"
            )

        raise cancellation


async def monitor_lock_connection(connection, ownership_lost):
    print("[SkyAlert AI] Scheduler ownership watchdog started.")

    try:
        while not ownership_lost.is_set():
            await asyncio.sleep(WATCHDOG_INTERVAL_SECONDS)

            if ownership_lost.is_set():
                break

            await _run_lock_health_check(connection)

    except asyncio.CancelledError:
        raise

    except Exception as error:
        print(
            "[SkyAlert AI] Scheduler ownership lost. "
            f"Database connection health check failed: {error}"
        )
        ownership_lost.set()

    finally:
        print("[SkyAlert AI] Scheduler ownership watchdog stopped.")


async def run_scheduler():
    shutdown_event = asyncio.Event()
    ownership_lost = asyncio.Event()

    lock_connection = None
    lock_acquired = False
    scheduler_started = False

    watchdog_task = None
    shutdown_wait_task = None

    def request_shutdown(signum, frame):
        print(f"\n[SkyAlert AI] Shutdown signal received: {signum}")
        shutdown_event.set()

    signal.signal(signal.SIGINT, request_shutdown)
    signal.signal(signal.SIGTERM, request_shutdown)

    try:
        print("[SkyAlert AI] Acquiring scheduler ownership...")

        lock_connection = engine.connect().execution_options(
            isolation_level="AUTOCOMMIT"
        )

        # Bound PostgreSQL statement execution time for this dedicated
        # scheduler connection only.
        lock_connection.execute(
            text("SET statement_timeout = '5s'")
        )

        lock_acquired = lock_connection.execute(
            text("SELECT pg_try_advisory_lock(:lock_id)"),
            {"lock_id": SCHEDULER_LOCK_ID},
        ).scalar_one()

        if not lock_acquired:
            print(
                "[SkyAlert AI] Another scheduler instance "
                "already owns the lock."
            )
            return 1

        print("[SkyAlert AI] Scheduler ownership acquired.")

        start_scheduler()
        scheduler_started = scheduler.running

        if not scheduler_started:
            raise RuntimeError("Scheduler failed to start.")

        print("[SkyAlert AI] Dedicated scheduler process is running.")

        watchdog_task = asyncio.create_task(
            monitor_lock_connection(
                lock_connection,
                ownership_lost,
            )
        )

        shutdown_wait_task = asyncio.create_task(shutdown_event.wait())

        await asyncio.wait(
            (watchdog_task, shutdown_wait_task),
            return_when=asyncio.FIRST_COMPLETED,
        )

        if ownership_lost.is_set():
            print(
                "[SkyAlert AI] Stopping because scheduler "
                "ownership was lost."
            )
            return 1

        return 0

    except Exception as error:
        print(f"[SkyAlert AI] Scheduler runner error: {error}")
        return 1

    finally:
        if watchdog_task is not None and not watchdog_task.done():
            watchdog_task.cancel()

        if watchdog_task is not None:
            try:
                await watchdog_task
            except asyncio.CancelledError:
                pass

        if shutdown_wait_task is not None and not shutdown_wait_task.done():
            shutdown_wait_task.cancel()

        if shutdown_wait_task is not None:
            try:
                await shutdown_wait_task
            except asyncio.CancelledError:
                pass

        try:
            if scheduler_started and scheduler.running:
                print(
                    "[SkyAlert AI] Starting graceful scheduler shutdown..."
                )
                await stop_scheduler_gracefully()

        except Exception as error:
            print(f"[SkyAlert AI] Scheduler shutdown error: {error}")

        finally:
            try:
                if lock_connection is not None:
                    try:
                        if lock_acquired and not ownership_lost.is_set():
                            unlocked = lock_connection.execute(
                                text("SELECT pg_advisory_unlock(:lock_id)"),
                                {"lock_id": SCHEDULER_LOCK_ID},
                            ).scalar_one()

                            print(
                                "[SkyAlert AI] Scheduler lock released:",
                                unlocked,
                            )

                        elif ownership_lost.is_set():
                            print(
                                "[SkyAlert AI] Lock connection lost; "
                                "skipping unlock on invalid connection."
                            )

                    except Exception as error:
                        print(
                            "[SkyAlert AI] Scheduler lock release error:",
                            error,
                        )

                    finally:
                        try:
                            lock_connection.close()
                            print(
                                "[SkyAlert AI] Database lock "
                                "connection closed."
                            )
                        except Exception as error:
                            print(
                                "[SkyAlert AI] Database connection "
                                "cleanup error:",
                                error,
                            )

            finally:
                try:
                    engine.dispose()
                    print("[SkyAlert AI] Database engine disposed.")
                except Exception as error:
                    print(
                        "[SkyAlert AI] Database engine disposal error:",
                        error,
                    )


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_scheduler()))
