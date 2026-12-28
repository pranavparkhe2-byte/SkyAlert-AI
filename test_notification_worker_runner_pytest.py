import asyncio
import signal

import pytest

from app.workers import notification_worker_runner as runner


class FakeResult:
    def __init__(self, value):
        self.value = value

    def scalar_one(self):
        return self.value


class FakeConnection:
    def __init__(self, lock_result=True):
        self.lock_result = lock_result
        self.closed = False
        self.executed = []
        self.execution_options_used = {}

    def execution_options(self, **options):
        self.execution_options_used = options
        return self

    def execute(self, statement, params=None):
        query = str(statement)
        self.executed.append((query, params))

        if "SET statement_timeout" in query:
            return FakeResult(True)

        if "pg_try_advisory_lock" in query:
            return FakeResult(self.lock_result)

        if "pg_advisory_unlock" in query:
            return FakeResult(True)

        if "SELECT 1" in query:
            return FakeResult(1)

        raise AssertionError(f"Unexpected SQL: {query}")

    def close(self):
        self.closed = True


class FakeEngine:
    def __init__(self, connection):
        self.connection = connection
        self.disposed = False

    def connect(self):
        return self.connection

    def dispose(self):
        self.disposed = True


@pytest.fixture
def fake_environment(monkeypatch):
    connection = FakeConnection()
    engine = FakeEngine(connection)

    monkeypatch.setattr(runner, "engine", engine)
    monkeypatch.setattr(
        runner.signal,
        "signal",
        lambda *args: None,
    )

    return connection, engine


@pytest.mark.asyncio
async def test_worker_runner_does_not_start_without_lock(
    monkeypatch,
):
    connection = FakeConnection(lock_result=False)
    engine = FakeEngine(connection)

    monkeypatch.setattr(runner, "engine", engine)
    monkeypatch.setattr(
        runner.signal,
        "signal",
        lambda *args: None,
    )

    started = False

    async def fake_worker(stop_event):
        nonlocal started
        started = True

    monkeypatch.setattr(runner, "run_worker", fake_worker)

    result = await runner.run_notification_worker()

    assert result == 1
    assert started is False
    assert connection.closed is True
    assert engine.disposed is True


@pytest.mark.asyncio
async def test_worker_runner_graceful_shutdown_releases_lock(
    monkeypatch,
    fake_environment,
):
    connection, engine = fake_environment

    started = asyncio.Event()
    handlers = {}

    async def fake_worker(stop_event):
        started.set()
        await stop_event.wait()

    monkeypatch.setattr(runner, "run_worker", fake_worker)
    monkeypatch.setattr(
        runner.signal,
        "signal",
        lambda sig, handler: handlers.__setitem__(sig, handler),
    )

    task = asyncio.create_task(runner.run_notification_worker())

    await asyncio.wait_for(started.wait(), timeout=5)

    handlers[signal.SIGINT](signal.SIGINT, None)

    result = await asyncio.wait_for(task, timeout=5)

    assert result == 0
    assert connection.closed is True
    assert engine.disposed is True

    statements = [query for query, _ in connection.executed]
    assert any("pg_advisory_unlock" in query for query in statements)


class FailingHealthConnection(FakeConnection):
    def execute(self, statement, params=None):
        if "SELECT 1" in str(statement):
            raise RuntimeError("Simulated lost database connection")

        return super().execute(statement, params)


@pytest.mark.asyncio
async def test_worker_stops_when_database_ownership_is_lost(
    monkeypatch,
):
    connection = FailingHealthConnection()
    engine = FakeEngine(connection)

    monkeypatch.setattr(runner, "engine", engine)
    monkeypatch.setattr(runner, "WATCHDOG_INTERVAL_SECONDS", 0.01)
    monkeypatch.setattr(
        runner.signal,
        "signal",
        lambda *args: None,
    )

    async def fake_worker(stop_event):
        await stop_event.wait()

    monkeypatch.setattr(runner, "run_worker", fake_worker)

    result = await asyncio.wait_for(
        runner.run_notification_worker(),
        timeout=5,
    )

    assert result == 1
    assert connection.closed is True
    assert engine.disposed is True

    statements = [query for query, _ in connection.executed]
    assert any("pg_try_advisory_lock" in query for query in statements)
    assert not any("pg_advisory_unlock" in query for query in statements)


@pytest.mark.asyncio
async def test_worker_runner_configures_database_statement_timeout(
    monkeypatch,
    fake_environment,
):
    connection, engine = fake_environment

    started = asyncio.Event()
    handlers = {}

    async def fake_worker(stop_event):
        started.set()
        await stop_event.wait()

    monkeypatch.setattr(runner, "run_worker", fake_worker)
    monkeypatch.setattr(
        runner.signal,
        "signal",
        lambda sig, handler: handlers.__setitem__(sig, handler),
    )

    task = asyncio.create_task(runner.run_notification_worker())

    await asyncio.wait_for(started.wait(), timeout=5)

    handlers[signal.SIGINT](signal.SIGINT, None)

    result = await asyncio.wait_for(task, timeout=5)

    assert result == 0
    assert connection.execution_options_used == {
        "isolation_level": "AUTOCOMMIT"
    }

    statements = [query for query, _ in connection.executed]
    assert any(
        "SET statement_timeout = '5s'" in query
        for query in statements
    )
import threading


class BlockingHealthConnection(FakeConnection):
    def __init__(self):
        super().__init__()
        self.check_started = threading.Event()
        self.release_check = threading.Event()
        self.closed_during_check = False

    def execute(self, statement, params=None):
        if "SELECT 1" in str(statement):
            self.check_started.set()
            self.release_check.wait(timeout=5)

            if not self.release_check.is_set():
                raise RuntimeError("Health check release timed out.")

            return FakeResult(1)

        return super().execute(statement, params)

    def close(self):
        if self.check_started.is_set() and not self.release_check.is_set():
            self.closed_during_check = True

        super().close()


@pytest.mark.asyncio
async def test_connection_is_not_closed_during_active_health_check(
    monkeypatch,
):
    connection = BlockingHealthConnection()
    engine = FakeEngine(connection)
    handlers = {}

    monkeypatch.setattr(runner, "engine", engine)
    monkeypatch.setattr(runner, "WATCHDOG_INTERVAL_SECONDS", 0.01)
    monkeypatch.setattr(
        runner.signal,
        "signal",
        lambda sig, handler: handlers.__setitem__(sig, handler),
    )

    async def fake_worker(stop_event):
        await stop_event.wait()

    monkeypatch.setattr(runner, "run_worker", fake_worker)

    task = asyncio.create_task(runner.run_notification_worker())

    try:
        started = await asyncio.to_thread(
            connection.check_started.wait,
            3,
        )
        assert started is True

        handlers[signal.SIGINT](signal.SIGINT, None)

        await asyncio.sleep(0.05)

        assert connection.closed is False
        assert connection.closed_during_check is False

    finally:
        connection.release_check.set()

    result = await asyncio.wait_for(task, timeout=5)

    assert result == 0
    assert connection.closed is True
    assert connection.closed_during_check is False
    assert engine.disposed is True

class UnlockFailConnection(FakeConnection):
    def execute(self, statement, params=None):
        if "pg_advisory_unlock" in str(statement):
            raise RuntimeError("Simulated unlock failure.")

        return super().execute(statement, params)


class CloseFailConnection(FakeConnection):
    def close(self):
        self.closed = True
        raise RuntimeError("Simulated connection close failure.")


@pytest.mark.asyncio
async def test_engine_disposed_when_advisory_unlock_fails(monkeypatch):
    connection = UnlockFailConnection()
    engine = FakeEngine(connection)

    monkeypatch.setattr(runner, "engine", engine)
    monkeypatch.setattr(
        runner.signal,
        "signal",
        lambda *args: None,
    )

    async def fake_worker(stop_event):
        return None

    monkeypatch.setattr(runner, "run_worker", fake_worker)

    result = await runner.run_notification_worker()

    assert result == 0
    assert connection.closed is True
    assert engine.disposed is True


@pytest.mark.asyncio
async def test_engine_disposed_when_connection_close_fails(monkeypatch):
    connection = CloseFailConnection()
    engine = FakeEngine(connection)

    monkeypatch.setattr(runner, "engine", engine)
    monkeypatch.setattr(
        runner.signal,
        "signal",
        lambda *args: None,
    )

    async def fake_worker(stop_event):
        return None

    monkeypatch.setattr(runner, "run_worker", fake_worker)

    result = await runner.run_notification_worker()

    assert result == 0
    assert connection.closed is True
    assert engine.disposed is True
