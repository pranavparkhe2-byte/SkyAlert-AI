import asyncio
import pytest

from app.scheduler import scheduler_runner


class FakeResult:
    def scalar_one(self):
        return 1


class FakeConnection:
    def __init__(self, fail_after=None):
        self.calls = 0
        self.fail_after = fail_after

    def execute(self, statement):
        self.calls += 1

        if self.fail_after is not None and self.calls > self.fail_after:
            raise RuntimeError("Simulated database connection failure")

        return FakeResult()


@pytest.mark.asyncio
async def test_watchdog_detects_connection_failure(monkeypatch):
    connection = FakeConnection(fail_after=1)
    ownership_lost = asyncio.Event()

    monkeypatch.setattr(
        scheduler_runner,
        "WATCHDOG_INTERVAL_SECONDS",
        0.01,
    )

    watchdog = asyncio.create_task(
        scheduler_runner.monitor_lock_connection(
            connection,
            ownership_lost,
        )
    )

    await asyncio.wait_for(ownership_lost.wait(), timeout=2)
    await asyncio.wait_for(watchdog, timeout=2)

    assert ownership_lost.is_set() is True
    assert connection.calls == 2


@pytest.mark.asyncio
async def test_watchdog_stops_cleanly_when_cancelled(monkeypatch):
    connection = FakeConnection()
    ownership_lost = asyncio.Event()

    monkeypatch.setattr(
        scheduler_runner,
        "WATCHDOG_INTERVAL_SECONDS",
        0.01,
    )

    watchdog = asyncio.create_task(
        scheduler_runner.monitor_lock_connection(
            connection,
            ownership_lost,
        )
    )

    await asyncio.sleep(0.03)

    watchdog.cancel()

    with pytest.raises(asyncio.CancelledError):
        await watchdog

    assert ownership_lost.is_set() is False

import threading


class BlockingConnection:
    def __init__(self):
        self.started = threading.Event()
        self.release = threading.Event()
        self.completed = False

    def execute(self, statement):
        self.started.set()
        self.release.wait(timeout=5)
        self.completed = True
        return FakeResult()


@pytest.mark.asyncio
async def test_watchdog_health_check_does_not_block_event_loop():
    connection = BlockingConnection()

    health_check = asyncio.create_task(
        scheduler_runner._run_lock_health_check(connection)
    )

    started = await asyncio.to_thread(
        connection.started.wait,
        2,
    )

    assert started is True

    # The database worker is blocked, but the event loop must remain responsive.
    await asyncio.wait_for(asyncio.sleep(0.05), timeout=1)

    assert health_check.done() is False

    connection.release.set()

    await asyncio.wait_for(health_check, timeout=2)

    assert connection.completed is True


@pytest.mark.asyncio
async def test_cancelled_health_check_waits_for_worker_before_finishing():
    connection = BlockingConnection()

    health_check = asyncio.create_task(
        scheduler_runner._run_lock_health_check(connection)
    )

    started = await asyncio.to_thread(
        connection.started.wait,
        2,
    )

    assert started is True

    health_check.cancel()

    await asyncio.sleep(0.05)

    # Cancellation must not finish while the database thread is using
    # the connection.
    assert health_check.done() is False
    assert connection.completed is False

    connection.release.set()

    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(health_check, timeout=2)

    assert connection.completed is True

@pytest.mark.asyncio
async def test_repeated_cancellation_waits_for_database_worker():
    connection = BlockingConnection()
    task = asyncio.create_task(
        scheduler_runner._run_lock_health_check(connection)
    )

    assert await asyncio.to_thread(connection.started.wait, 2)

    task.cancel()
    await asyncio.sleep(0.05)
    task.cancel()
    await asyncio.sleep(0.05)

    assert not task.done()
    assert not connection.completed

    connection.release.set()

    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, timeout=2)

    assert connection.completed


@pytest.mark.asyncio
async def test_worker_exception_during_cancellation_does_not_mask_cancellation():
    class FailingBlockingConnection(BlockingConnection):
        def execute(self, statement):
            self.started.set()
            self.release.wait(timeout=5)
            self.completed = True
            raise RuntimeError("Simulated database failure")

    connection = FailingBlockingConnection()
    task = asyncio.create_task(
        scheduler_runner._run_lock_health_check(connection)
    )

    assert await asyncio.to_thread(connection.started.wait, 2)

    task.cancel()
    await asyncio.sleep(0.05)

    assert not task.done()

    connection.release.set()

    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, timeout=2)

    assert connection.completed
