import pytest

from app.scheduler import scheduler_service


class FakeScheduler:
    def __init__(self, running=False):
        self.running = running
        self.jobs = []
        self.started = False
        self.shutdown_called = False

    def add_job(self, func, **kwargs):
        self.jobs.append({
            "func": func,
            **kwargs,
        })

    def start(self):
        self.started = True
        self.running = True

    def shutdown(self, wait=False):
        self.shutdown_called = True
        self.running = False


def test_scheduler_starts_successfully(monkeypatch):
    fake_scheduler = FakeScheduler()

    monkeypatch.setattr(
        scheduler_service,
        "scheduler",
        fake_scheduler,
    )

    scheduler_service.start_scheduler()

    assert fake_scheduler.started is True
    assert fake_scheduler.running is True
    assert len(fake_scheduler.jobs) == 2


def test_scheduler_does_not_start_twice(monkeypatch):
    fake_scheduler = FakeScheduler(running=True)

    monkeypatch.setattr(
        scheduler_service,
        "scheduler",
        fake_scheduler,
    )

    scheduler_service.start_scheduler()

    assert fake_scheduler.started is False
    assert len(fake_scheduler.jobs) == 0


def test_scheduler_registers_correct_jobs(monkeypatch):
    fake_scheduler = FakeScheduler()

    monkeypatch.setattr(
        scheduler_service,
        "scheduler",
        fake_scheduler,
    )

    scheduler_service.start_scheduler()

    jobs = {
        job["id"]: job
        for job in fake_scheduler.jobs
    }

    assert "hourly_weather_monitoring" in jobs
    assert "daily_morning_forecast_check" in jobs

    hourly_job = jobs["hourly_weather_monitoring"]
    morning_job = jobs["daily_morning_forecast_check"]

    assert hourly_job["func"] == scheduler_service._run_tracked
    assert hourly_job["args"] == [scheduler_service.scheduled_weather_monitoring]
    assert morning_job["func"] == scheduler_service._run_tracked
    assert morning_job["args"] == [scheduler_service.scheduled_morning_forecast_check]

    assert hourly_job["max_instances"] == 1
    assert morning_job["max_instances"] == 1

    assert hourly_job["coalesce"] is True
    assert morning_job["coalesce"] is True


def test_scheduler_stops_successfully(monkeypatch):
    fake_scheduler = FakeScheduler(running=True)

    monkeypatch.setattr(
        scheduler_service,
        "scheduler",
        fake_scheduler,
    )

    scheduler_service.stop_scheduler()

    assert fake_scheduler.shutdown_called is True
    assert fake_scheduler.running is False


def test_scheduler_does_not_stop_when_already_stopped(monkeypatch):
    fake_scheduler = FakeScheduler(running=False)

    monkeypatch.setattr(
        scheduler_service,
        "scheduler",
        fake_scheduler,
    )

    scheduler_service.stop_scheduler()

    assert fake_scheduler.shutdown_called is False
