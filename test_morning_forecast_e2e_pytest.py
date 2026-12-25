import pytest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database.models import (
    Base,
    MonitoredLocation,
    MorningForecastLog,
)


@pytest.fixture
def test_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(engine)

    yield engine

    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def setup_test_location(test_engine):
    with Session(test_engine) as session:
        location = MonitoredLocation(
            name="Pune",
            country="India",
            state="Maharashtra",
            latitude=18.5204,
            longitude=73.8567,
            timezone="Asia/Kolkata",
            is_active=True,
        )

        session.add(location)
        session.commit()

        return {
            "location_id": location.id,
        }

import pytest
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.services import morning_forecast_service


@pytest.mark.asyncio
async def test_morning_forecast_generation_end_to_end(
    test_engine,
    setup_test_location,
    monkeypatch,
):
    monkeypatch.setattr(
        morning_forecast_service,
        "engine",
        test_engine,
    )

    weather_data = {
        "current": {
            "temperature_2m": 25,
            "relative_humidity_2m": 50,
            "wind_speed_10m": 10,
            "weather_code": 0,
        },
        "hourly": {
            "temperature_2m": [25, 26, 27],
            "precipitation_probability": [10, 20, 30],
        },
    }

    async def mock_get_weather(latitude, longitude, timezone):
        return weather_data

    def mock_format_forecast(location, country, weather):
        return f"Morning forecast for {location}, {country}"

    monkeypatch.setattr(
        morning_forecast_service,
        "get_weather",
        mock_get_weather,
    )

    monkeypatch.setattr(
        morning_forecast_service,
        "format_forecast",
        mock_format_forecast,
    )

    result = await morning_forecast_service.run_morning_forecasts(
        force=True,
        dry_run=False,
    )

    assert result["locations_checked"] == 1
    assert result["forecasts_due"] == 1
    assert result["forecasts_generated"] == 1
    assert result["already_generated"] == 0
    assert result["errors"] == []

    with Session(test_engine) as session:
        logs = session.scalars(
            select(MorningForecastLog)
        ).all()

        assert len(logs) == 1
        assert logs[0].location_id == setup_test_location["location_id"]

@pytest.mark.asyncio
async def test_duplicate_morning_forecast_is_prevented(
    test_engine,
    setup_test_location,
    monkeypatch,
):
    monkeypatch.setattr(
        morning_forecast_service,
        "engine",
        test_engine,
    )

    weather_calls = []

    async def mock_get_weather(latitude, longitude, timezone):
        weather_calls.append(latitude)
        return {"current": {}, "hourly": {}}

    monkeypatch.setattr(
        morning_forecast_service,
        "get_weather",
        mock_get_weather,
    )

    monkeypatch.setattr(
        morning_forecast_service,
        "format_forecast",
        lambda location, country, weather: "Test forecast",
    )

    first_result = await morning_forecast_service.run_morning_forecasts(
        force=True,
        dry_run=False,
    )

    second_result = await morning_forecast_service.run_morning_forecasts(
        force=True,
        dry_run=False,
    )

    assert first_result["forecasts_generated"] == 1
    assert second_result["already_generated"] == 1
    assert second_result["forecasts_generated"] == 0

    assert len(weather_calls) == 1

    with Session(test_engine) as session:
        logs = session.scalars(
            select(MorningForecastLog)
        ).all()

        assert len(logs) == 1

@pytest.mark.asyncio
async def test_duplicate_morning_forecast_is_prevented(
    test_engine,
    setup_test_location,
    monkeypatch,
):
    monkeypatch.setattr(
        morning_forecast_service,
        "engine",
        test_engine,
    )

    weather_calls = []

    async def mock_get_weather(latitude, longitude, timezone):
        weather_calls.append(latitude)
        return {"current": {}, "hourly": {}}

    monkeypatch.setattr(
        morning_forecast_service,
        "get_weather",
        mock_get_weather,
    )

    monkeypatch.setattr(
        morning_forecast_service,
        "format_forecast",
        lambda location, country, weather: "Test forecast",
    )

    first_result = await morning_forecast_service.run_morning_forecasts(
        force=True,
        dry_run=False,
    )

    second_result = await morning_forecast_service.run_morning_forecasts(
        force=True,
        dry_run=False,
    )

    assert first_result["forecasts_generated"] == 1
    assert second_result["already_generated"] == 1
    assert second_result["forecasts_generated"] == 0

    assert len(weather_calls) == 1

    with Session(test_engine) as session:
        logs = session.scalars(
            select(MorningForecastLog)
        ).all()

        assert len(logs) == 1

@pytest.mark.asyncio
async def test_morning_forecast_dry_run_does_not_save_log(
    test_engine,
    setup_test_location,
    monkeypatch,
):
    monkeypatch.setattr(
        morning_forecast_service,
        "engine",
        test_engine,
    )

    async def mock_get_weather(latitude, longitude, timezone):
        return {"current": {}, "hourly": {}}

    monkeypatch.setattr(
        morning_forecast_service,
        "get_weather",
        mock_get_weather,
    )

    monkeypatch.setattr(
        morning_forecast_service,
        "format_forecast",
        lambda location, country, weather: "Test forecast",
    )

    result = await morning_forecast_service.run_morning_forecasts(
        force=True,
        dry_run=True,
    )

    assert result["locations_checked"] == 1
    assert result["forecasts_due"] == 1
    assert result["forecasts_generated"] == 1
    assert result["errors"] == []

    with Session(test_engine) as session:
        logs = session.scalars(
            select(MorningForecastLog)
        ).all()

        assert len(logs) == 0

@pytest.mark.asyncio
async def test_morning_forecast_weather_failure_is_logged(
    test_engine,
    setup_test_location,
    monkeypatch,
):
    monkeypatch.setattr(
        morning_forecast_service,
        "engine",
        test_engine,
    )

    async def mock_get_weather(latitude, longitude, timezone):
        raise RuntimeError("Simulated weather API failure")

    monkeypatch.setattr(
        morning_forecast_service,
        "get_weather",
        mock_get_weather,
    )

    result = await morning_forecast_service.run_morning_forecasts(
        force=True,
        dry_run=False,
    )

    assert result["locations_checked"] == 1
    assert result["forecasts_due"] == 1
    assert result["forecasts_generated"] == 0
    assert len(result["errors"]) == 1
    assert "Simulated weather API failure" in result["errors"][0]["error"]

    with Session(test_engine) as session:
        logs = session.scalars(
            select(MorningForecastLog)
        ).all()

        assert len(logs) == 0

@pytest.mark.asyncio
async def test_morning_forecast_is_not_generated_before_7_am(
    test_engine,
    setup_test_location,
    monkeypatch,
):
    from datetime import datetime as RealDateTime

    class MockDateTime:
        @classmethod
        def now(cls, tz=None):
            return RealDateTime(
                2026, 12, 24, 10, 0, 0, tzinfo=tz
            )

    monkeypatch.setattr(
        morning_forecast_service,
        "engine",
        test_engine,
    )

    monkeypatch.setattr(
        morning_forecast_service,
        "datetime",
        MockDateTime,
    )

    weather_calls = []

    async def mock_get_weather(latitude, longitude, timezone):
        weather_calls.append(latitude)
        return {"current": {}, "hourly": {}}

    monkeypatch.setattr(
        morning_forecast_service,
        "get_weather",
        mock_get_weather,
    )

    result = await morning_forecast_service.run_morning_forecasts(
        force=False,
        dry_run=False,
    )

    assert result["locations_checked"] == 1
    assert result["not_due"] == 1
    assert result["forecasts_due"] == 0
    assert result["forecasts_generated"] == 0
    assert weather_calls == []

    with Session(test_engine) as session:
        logs = session.scalars(
            select(MorningForecastLog)
        ).all()

        assert len(logs) == 0

@pytest.mark.asyncio
async def test_morning_forecast_is_generated_at_7_am(
    test_engine,
    setup_test_location,
    monkeypatch,
):
    from datetime import datetime as RealDateTime

    class MockDateTime:
        @classmethod
        def now(cls, tz=None):
            return RealDateTime(
                2026, 12, 24, 7, 0, 0, tzinfo=tz
            )

    monkeypatch.setattr(
        morning_forecast_service,
        "engine",
        test_engine,
    )

    monkeypatch.setattr(
        morning_forecast_service,
        "datetime",
        MockDateTime,
    )

    async def mock_get_weather(latitude, longitude, timezone):
        return {"current": {}, "hourly": {}}

    monkeypatch.setattr(
        morning_forecast_service,
        "get_weather",
        mock_get_weather,
    )

    monkeypatch.setattr(
        morning_forecast_service,
        "format_forecast",
        lambda location, country, weather: "7 AM Forecast",
    )

    result = await morning_forecast_service.run_morning_forecasts(
        force=False,
        dry_run=False,
    )

    assert result["locations_checked"] == 1
    assert result["forecasts_due"] == 1
    assert result["forecasts_generated"] == 1
    assert result["errors"] == []

    with Session(test_engine) as session:
        logs = session.scalars(
            select(MorningForecastLog)
        ).all()

        assert len(logs) == 1
