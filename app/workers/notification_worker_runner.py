import asyncio
import signal

from sqlalchemy import text

from app.database.connection import engine
from app.workers.notification_retry_worker import run_worker


WORKER_LOCK_ID = 847291037
WATCHDOG_INTERVAL_SECONDS = 10


async def run_notification_worker():
    stop_event = asyncio.Event()

    lock_connection = None
    lock_acquired = False
    ownership_lost = False
    watchdog_task = None
    worker_task = None

    def request_shutdown(signum, frame):
        print(
            f"\n[SkyAlert AI] Notification worker shutdown signal: {signum}"
        )
        stop_event.set()

    signal.signal(signal.SIGINT, request_shutdown)
    signal.signal(signal.SIGTERM, request_shutdown)

    async def run_lock_health_check(connection):
        database_check = asyncio.create_task(
            asyncio.to_thread(
                lambda: connection.execute(text("SELECT 1"))
            )
        )

        try:
            return await asyncio.shield(database_check)

        except asyncio.CancelledError as cancellation:
            while not database_check.done():
                try:
                    await asyncio.shield(database_check)
                except asyncio.CancelledError:
                    continue
                except Exception:
                    break

            try:
                database_check.result()
            except Exception as error:
                print(
                    "[SkyAlert AI] Database health check failed "
                    "during cancellation:",
                    error,
                )

            raise cancellation

    async def monitor_lock():
        nonlocal ownership_lost

        try:
            while not stop_event.is_set():
                await asyncio.sleep(WATCHDOG_INTERVAL_SECONDS)

                if stop_event.is_set():
                    break

                await run_lock_health_check(lock_connection)

        except asyncio.CancelledError:
            raise

        except Exception as error:
            ownership_lost = True
            print(
                "[SkyAlert AI] Notification worker ownership lost:",
                error,
            )
            stop_event.set()

    try:
        print("[SkyAlert AI] Acquiring notification worker lock...")

        lock_connection = engine.connect().execution_options(
            isolation_level="AUTOCOMMIT"
        )

        lock_connection.execute(
            text("SET statement_timeout = '5s'")
        )

        lock_acquired = lock_connection.execute(
            text("SELECT pg_try_advisory_lock(:lock_id)"),
            {"lock_id": WORKER_LOCK_ID},
        ).scalar_one()

        if not lock_acquired:
            print(
                "[SkyAlert AI] Another notification worker "
                "already owns the lock."
            )
            return 1

        print("[SkyAlert AI] Notification worker lock acquired.")

        watchdog_task = asyncio.create_task(monitor_lock())
        worker_task = asyncio.create_task(run_worker(stop_event))

        await worker_task

        return 1 if ownership_lost else 0

    except asyncio.CancelledError:
        stop_event.set()
        raise

    except Exception as error:
        print("[SkyAlert AI] Notification worker runner error:", error)
        return 1

    finally:
        stop_event.set()

        if watchdog_task is not None:
            watchdog_task.cancel()

            try:
                await watchdog_task
            except asyncio.CancelledError:
                pass

        if worker_task is not None and not worker_task.done():
            try:
                await worker_task
            except asyncio.CancelledError:
                pass
            except Exception as error:
                print(
                    "[SkyAlert AI] Worker shutdown error:",
                    error,
                )

        if lock_connection is not None:
            try:
                if lock_acquired and not ownership_lost:
                    unlocked = lock_connection.execute(
                        text("SELECT pg_advisory_unlock(:lock_id)"),
                        {"lock_id": WORKER_LOCK_ID},
                    ).scalar_one()

                    print(
                        "[SkyAlert AI] Notification worker lock released:",
                        unlocked,
                    )

            except Exception as error:
                print(
                    "[SkyAlert AI] Worker lock release error:",
                    error,
                )

            finally:
                try:
                    lock_connection.close()
                except Exception as error:
                    print(
                        "[SkyAlert AI] Worker connection close error:",
                        error,
                    )

        engine.dispose()
        print("[SkyAlert AI] Notification worker runner stopped.")


if __name__ == "__main__":
    raise SystemExit(
        asyncio.run(run_notification_worker())
    )
