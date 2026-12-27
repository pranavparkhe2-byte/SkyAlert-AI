import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.date import DateTrigger

from app.scheduler import scheduler_service


@pytest.mark.asyncio
async def test_real_apscheduler_waits_for_active_job_on_shutdown(
    monkeypatch,
):
    real_scheduler = AsyncIOScheduler(timezone="UTC")

    started = asyncio.Event()
    allow_completion = asyncio.Event()
    completed = asyncio.Event()

    monkeypatch.setattr(
        scheduler_service,
        "scheduler",
        real_scheduler,
    )

    scheduler_service._active_jobs.clear()

    async def controlled_job():
        started.set()
        await allow_completion.wait()
        completed.set()

    real_scheduler.add_job(
        scheduler_service._run_tracked,
        trigger=DateTrigger(
            run_date=datetime.now(timezone.utc) + timedelta(seconds=0.2)
        ),
        args=[controlled_job],
        id="integration_test_job",
    )

    real_scheduler.start()

    try:
        await asyncio.wait_for(started.wait(), timeout=5)

        shutdown_task = asyncio.create_task(
            scheduler_service.stop_scheduler_gracefully()
        )

        await asyncio.sleep(0.05)

        assert real_scheduler.running is True
        assert shutdown_task.done() is False
        assert completed.is_set() is False

        allow_completion.set()

        await asyncio.wait_for(shutdown_task, timeout=5)

        assert completed.is_set() is True
        assert real_scheduler.running is False
        assert len(scheduler_service._active_jobs) == 0

    finally:
        allow_completion.set()

        if real_scheduler.running:
            await scheduler_service.stop_scheduler_gracefully()
