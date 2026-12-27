import asyncio

import pytest

from app.scheduler import scheduler_service


class GracefulFakeScheduler:
    def __init__(self):
        self.running = True
        self.paused = False
        self.shutdown_called = False

    def pause(self):
        self.paused = True

    def shutdown(self, wait=False):
        self.shutdown_called = True
        self.running = False


@pytest.mark.asyncio
async def test_graceful_shutdown_waits_for_active_jobs(monkeypatch):
    fake_scheduler = GracefulFakeScheduler()
    job_started = asyncio.Event()
    allow_job_to_finish = asyncio.Event()
    job_finished = asyncio.Event()

    monkeypatch.setattr(
        scheduler_service,
        "scheduler",
        fake_scheduler,
    )

    scheduler_service._active_jobs.clear()

    async def fake_job():
        job_started.set()
        await allow_job_to_finish.wait()
        job_finished.set()

    job_task = asyncio.create_task(
        scheduler_service._run_tracked(fake_job)
    )

    await job_started.wait()

    shutdown_task = asyncio.create_task(
        scheduler_service.stop_scheduler_gracefully()
    )

    await asyncio.sleep(0)

    assert fake_scheduler.paused is True
    assert fake_scheduler.shutdown_called is False
    assert job_finished.is_set() is False

    allow_job_to_finish.set()

    await asyncio.wait_for(job_task, timeout=2)
    await asyncio.wait_for(shutdown_task, timeout=2)

    assert job_finished.is_set() is True
    assert fake_scheduler.shutdown_called is True
    assert scheduler_service._active_jobs == set()
