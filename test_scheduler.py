import asyncio

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.events import EVENT_JOB_EXECUTED, EVENT_JOB_ERROR

from app.scheduler.scheduler_service import scheduled_weather_monitoring


async def main():
    completed = asyncio.Event()

    test_scheduler = AsyncIOScheduler(timezone="UTC")

    def job_listener(event):
        if event.job_id == "scheduler_execution_test":
            if event.exception:
                print("Scheduler job failed:", event.exception)
            else:
                print("Scheduler job completed successfully.")

            completed.set()

    test_scheduler.add_listener(
        job_listener,
        EVENT_JOB_EXECUTED | EVENT_JOB_ERROR
    )

    test_scheduler.add_job(
        scheduled_weather_monitoring,
        trigger="interval",
        seconds=2,
        id="scheduler_execution_test",
        max_instances=1
    )

    test_scheduler.start()

    print("Scheduler test started.")
    print("Waiting for monitoring to finish...")

    try:
        await asyncio.wait_for(completed.wait(), timeout=90)
    except asyncio.TimeoutError:
        print("Test timed out: monitoring did not finish within 90 seconds.")
    finally:
        test_scheduler.shutdown(wait=False)

    print("Scheduler execution test completed.")


if __name__ == "__main__":
    asyncio.run(main())
