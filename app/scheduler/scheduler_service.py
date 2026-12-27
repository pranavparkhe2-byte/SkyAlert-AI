import asyncio

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.services.monitoring_service import run_weather_monitoring
from app.services.morning_forecast_service import run_morning_forecasts


scheduler = AsyncIOScheduler(timezone="UTC")

_active_jobs: set[asyncio.Task] = set()


async def _run_tracked(job):
    task = asyncio.current_task()

    if task is not None:
        _active_jobs.add(task)

    try:
        await job()
    finally:
        if task is not None:
            _active_jobs.discard(task)


async def scheduled_weather_monitoring():
    print("\n[SkyAlert AI] Hourly monitoring started.")

    result = await run_weather_monitoring()

    print("[SkyAlert AI] Hourly monitoring completed.")
    print(f"Locations checked: {result['locations_checked']}")
    print(f"Alerts detected: {result['alerts_detected']}")
    print(f"Alerts saved: {result['alerts_saved']}")
    print(f"Errors: {len(result['errors'])}")

    if result["errors"]:
        for error in result["errors"]:
            print(error)


async def scheduled_morning_forecast_check():
    print("\n[SkyAlert AI] Checking morning forecast schedule...")

    result = await run_morning_forecasts()

    if result["forecasts_due"] > 0 or result["errors"]:
        print("[SkyAlert AI] Morning forecast check completed.")
        print(f"Locations checked: {result['locations_checked']}")
        print(f"Forecasts generated: {result['forecasts_generated']}")
        print(f"Already generated: {result['already_generated']}")
        print(f"Errors: {len(result['errors'])}")

        if result["errors"]:
            for error in result["errors"]:
                print(error)


def start_scheduler():
    if scheduler.running:
        print("[SkyAlert AI] Scheduler is already running.")
        return

    scheduler.add_job(
        _run_tracked,
        args=[scheduled_weather_monitoring],
        trigger=CronTrigger(minute=0),
        id="hourly_weather_monitoring",
        name="Hourly Weather Monitoring",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    scheduler.add_job(
        _run_tracked,
        args=[scheduled_morning_forecast_check],
        trigger=CronTrigger(minute="*"),
        id="daily_morning_forecast_check",
        name="Daily Morning Forecast Check",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    scheduler.start()

    print("[SkyAlert AI] Scheduler started successfully.")
    print("[SkyAlert AI] Hourly weather monitoring: enabled.")
    print("[SkyAlert AI] Local morning forecast: 7:00 AM.")
    print("[SkyAlert AI] Morning schedule check: every minute.")


async def stop_scheduler_gracefully():
    if not scheduler.running:
        return

    print("[SkyAlert AI] Pausing scheduler...")
    scheduler.pause()

    # Allow already-dispatched coroutine jobs to start and register.
    await asyncio.sleep(0)

    while _active_jobs:
        running_jobs = tuple(_active_jobs)

        print(
            f"[SkyAlert AI] Waiting for {len(running_jobs)} active job(s)..."
        )

        await asyncio.gather(
            *running_jobs,
            return_exceptions=True,
        )

    print("[SkyAlert AI] All tracked jobs have finished.")

    scheduler.shutdown(wait=False)

    # AsyncIOScheduler schedules its shutdown callback on the event loop.
    while scheduler.running:
        await asyncio.sleep(0.01)

    print("[SkyAlert AI] Scheduler stopped gracefully.")


def stop_scheduler():
    """Immediate shutdown retained for compatibility with existing tests."""
    if scheduler.running:
        scheduler.shutdown(wait=False)
        print("[SkyAlert AI] Scheduler stopped.")
