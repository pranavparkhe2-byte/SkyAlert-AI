ï»¿import asyncio

import pytest

from app.scheduler import scheduler_runner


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

    def execution_options(self, **options):
        self.execution_options_used = options
        return self

    def execute(self, statement, params=None):
        self.executed.append((str(statement), params))

        if "SET statement_timeout" in str(statement):
            return FakeResult(True)

        if "pg_try_advisory_lock" in str(statement):
            return FakeResult(self.lock_result)

        if "pg_advisory_unlock" in str(statement):
            return FakeResult(True)

        if "SELECT 1" in str(statement):
            return FakeResult(1)

        raise AssertionError("Unexpected SQL statement")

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


class FakeScheduler:
    def __init__(self):
        self.running = False


@pytest.fixture
def fake_environment(monkeypatch):
    connection = FakeConnection()
    engine = FakeEngine(connection)
    fake_scheduler = FakeScheduler()

    monkeypatch.setattr(scheduler_runner, "engine", engine)
    monkeypatch.setattr(scheduler_runner, "scheduler", fake_scheduler)
    monkeypatch.setattr(
        scheduler_runner.signal,
        "signal",
        lambda *args: None,
    )

    return connection, engine, fake_scheduler


@pytest.mark.asyncio
async def test_runner_does_not_start_when_lock_is_unavailable(
    monkeypatch,
):
    connection = FakeConnection(lock_result=False)
    engine = FakeEngine(connection)
    fake_scheduler = FakeScheduler()

    monkeypatch.setattr(scheduler_runner, "engine", engine)
    monkeypatch.setattr(scheduler_runner, "scheduler", fake_scheduler)
    monkeypatch.setattr(
        scheduler_runner.signal,
        "signal",
        lambda *args: None,
    )

    started = False

    def fake_start():
        nonlocal started
        started = True


    monkeypatch.setattr(scheduler_runner, "start_scheduler", fake_start)

    result = await scheduler_runner.run_scheduler()

    assert result == 1
    assert started is False
    assert fake_scheduler.running is False
    assert connection.closed is True
    assert engine.disposed is True


@pytest.mark.asyncio
async def test_runner_releases_lock_after_scheduler_startup_failure(
    monkeypatch,
    fake_environment,
):
    connection, engine, fake_scheduler = fake_environment

    def failing_start():
        raise RuntimeError("Simulated startup failure")

    monkeypatch.setattr(
        scheduler_runner,
        "start_scheduler",
        failing_start,
    )

    result = await scheduler_runner.run_scheduler()

    assert result == 1
    assert connection.closed is True
    assert engine.disposed is True

    executed_sql = [query for query, _ in connection.executed]
    assert any("pg_try_advisory_lock" in query for query in executed_sql)
    assert any("pg_advisory_unlock" in query for query in executed_sql)

@pytest.mark.asyncio
async def test_runner_graceful_shutdown_releases_lock(
    monkeypatch,
    fake_environment,
):
    connection, engine, fake_scheduler = fake_environment

    started = asyncio.Event()
    handlers = {}
    shutdown_called = False

    def fake_start():
        fake_scheduler.running = True
        started.set()

    async def fake_graceful_stop():
        nonlocal shutdown_called
        shutdown_called = True
        fake_scheduler.running = False


    monkeypatch.setattr(scheduler_runner, "start_scheduler", fake_start)
    monkeypatch.setattr(
        scheduler_runner,
        "stop_scheduler_gracefully",
        fake_graceful_stop,
    )

    monkeypatch.setattr(
        scheduler_runner.signal,
        "signal",
        lambda sig, handler: handlers.__setitem__(sig, handler),
    )

    task = asyncio.create_task(scheduler_runner.run_scheduler())

    await started.wait()

    handlers[__import__("signal").SIGINT](
        __import__("signal").SIGINT,
        None,
    )

    result = await asyncio.wait_for(task, timeout=5)

    assert result == 0
    assert shutdown_called is True
    assert connection.closed is True
    assert engine.disposed is True

    executed_sql = [query for query, _ in connection.executed]
    assert any("pg_advisory_unlock" in query for query in executed_sql)






class FailingHealthConnection(FakeConnection):
    def execute(self, statement, params=None):
        if "SELECT 1" in str(statement):
            raise RuntimeError("Simulated lost database connection")
        return super().execute(statement, params)


@pytest.mark.asyncio
async def test_runner_stops_scheduler_when_ownership_is_lost(monkeypatch):
    connection = FailingHealthConnection()
    engine = FakeEngine(connection)
    fake_scheduler = FakeScheduler()

    shutdown_called = asyncio.Event()

    monkeypatch.setattr(scheduler_runner, "engine", engine)
    monkeypatch.setattr(scheduler_runner, "scheduler", fake_scheduler)
    monkeypatch.setattr(scheduler_runner, "WATCHDOG_INTERVAL_SECONDS", 0.01)
    monkeypatch.setattr(scheduler_runner.signal, "signal", lambda *args: None)

    def fake_start():
        fake_scheduler.running = True

    async def fake_graceful_stop():
        shutdown_called.set()
        fake_scheduler.running = False

    monkeypatch.setattr(scheduler_runner, "start_scheduler", fake_start)
    monkeypatch.setattr(
        scheduler_runner,
        "stop_scheduler_gracefully",
        fake_graceful_stop,
    )

    result = await asyncio.wait_for(
        scheduler_runner.run_scheduler(),
        timeout=5,
    )

    assert result == 1
    assert shutdown_called.is_set()
    assert fake_scheduler.running is False
    assert connection.closed is True
    assert engine.disposed is True

    executed_sql = [query for query, _ in connection.executed]
    assert any("pg_try_advisory_lock" in query for query in executed_sql)
    assert not any("pg_advisory_unlock" in query for query in executed_sql)


class UnlockFailConnection(FakeConnection):
    def execute(self, statement, params=None):
        if "pg_advisory_unlock" in str(statement):
            raise RuntimeError("Simulated unlock failure")
        return super().execute(statement, params)


class CloseFailConnection(FakeConnection):
    def __init__(self):
        super().__init__()
        self.close_attempted = False

    def close(self):
        self.close_attempted = True
        raise RuntimeError("Simulated connection close failure")


@pytest.mark.asyncio
async def test_engine_disposed_when_lock_release_fails(monkeypatch):
    connection = UnlockFailConnection()
    engine = FakeEngine(connection)
    fake_scheduler = FakeScheduler()
    handlers = {}
    started = asyncio.Event()

    monkeypatch.setattr(scheduler_runner, "engine", engine)
    monkeypatch.setattr(scheduler_runner, "scheduler", fake_scheduler)
    monkeypatch.setattr(
        scheduler_runner.signal,
        "signal",
        lambda sig, handler: handlers.__setitem__(sig, handler),
    )

    def fake_start():
        fake_scheduler.running = True
        started.set()

    async def fake_stop():
        fake_scheduler.running = False

    monkeypatch.setattr(scheduler_runner, "start_scheduler", fake_start)
    monkeypatch.setattr(
        scheduler_runner,
        "stop_scheduler_gracefully",
        fake_stop,
    )

    task = asyncio.create_task(scheduler_runner.run_scheduler())
    await started.wait()

    handlers[__import__("signal").SIGINT](
        __import__("signal").SIGINT,
        None,
    )

    result = await asyncio.wait_for(task, timeout=5)

    assert result == 0
    assert connection.closed is True
    assert engine.disposed is True


@pytest.mark.asyncio
async def test_engine_disposed_when_connection_close_fails(monkeypatch):
    connection = CloseFailConnection()
    engine = FakeEngine(connection)
    fake_scheduler = FakeScheduler()
    handlers = {}
    started = asyncio.Event()

    monkeypatch.setattr(scheduler_runner, "engine", engine)
    monkeypatch.setattr(scheduler_runner, "scheduler", fake_scheduler)
    monkeypatch.setattr(
        scheduler_runner.signal,
        "signal",
        lambda sig, handler: handlers.__setitem__(sig, handler),
    )

    def fake_start():
        fake_scheduler.running = True
        started.set()

    async def fake_stop():
        fake_scheduler.running = False

    monkeypatch.setattr(scheduler_runner, "start_scheduler", fake_start)
    monkeypatch.setattr(
        scheduler_runner,
        "stop_scheduler_gracefully",
        fake_stop,
    )

    task = asyncio.create_task(scheduler_runner.run_scheduler())
    await started.wait()

    handlers[__import__("signal").SIGINT](
        __import__("signal").SIGINT,
        None,
    )

    result = await asyncio.wait_for(task, timeout=5)

    assert result == 0
    assert connection.close_attempted is True
    assert engine.disposed is True


@pytest.mark.asyncio
async def test_runner_configures_database_statement_timeout(
    monkeypatch,
    fake_environment,
):
    connection, engine, fake_scheduler = fake_environment

    started = asyncio.Event()
    handlers = {}

    def fake_start():
        fake_scheduler.running = True
        started.set()

    async def fake_stop():
        fake_scheduler.running = False

    monkeypatch.setattr(scheduler_runner, "start_scheduler", fake_start)
    monkeypatch.setattr(
        scheduler_runner,
        "stop_scheduler_gracefully",
        fake_stop,
    )
    monkeypatch.setattr(
        scheduler_runner.signal,
        "signal",
        lambda sig, handler: handlers.__setitem__(sig, handler),
    )

    task = asyncio.create_task(scheduler_runner.run_scheduler())
    await started.wait()

    handlers[__import__("signal").SIGINT](
        __import__("signal").SIGINT,
        None,
    )

    result = await asyncio.wait_for(task, timeout=5)

    assert result == 0
    assert connection.execution_options_used == {
        "isolation_level": "AUTOCOMMIT"
    }

    statements = [query for query, _ in connection.executed]
    assert any("SET statement_timeout = '5s'" in query for query in statements)
