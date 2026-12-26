import pytest
from datetime import datetime as RealDateTime

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database.models import (
    Base,
    User,
    MonitoredLocation,
    UserLocation,
    NotificationPreference,
    TelegramUser,
)
from app.services import morning_forecast_service as service


@pytest.mark.asyncio
async def test_morning_forecast_respects_each_user_time(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    monkeypatch.setattr(service, "engine", engine)

    with Session(engine) as session:
        location = MonitoredLocation(
            name="Pune",
            country="India",
            state="Maharashtra",
            latitude=18.5204,
            longitude=73.8567,
            timezone="Asia/Kolkata",
            is_active=True,
        )
        early_user = User(email="early@example.com")
        later_user = User(email="later@example.com")

        session.add_all([location, early_user, later_user])
        session.flush()

        session.add_all([
            UserLocation(user_id=early_user.id, location_id=location.id),
            UserLocation(user_id=later_user.id, location_id=location.id),
            NotificationPreference(
                user_id=early_user.id,
                morning_forecast=True,
                morning_time="06:30",
            ),
            NotificationPreference(
                user_id=later_user.id,
                morning_forecast=True,
                morning_time="07:00",
            ),
            TelegramUser(
                telegram_id=10001,
                chat_id=10001,
                user_id=early_user.id,
                is_active=True,
            ),
            TelegramUser(
                telegram_id=10002,
                chat_id=10002,
                user_id=later_user.id,
                is_active=True,
            ),
        ])
        session.commit()

        early_user_id = early_user.id
        later_user_id = later_user.id

    class MockDateTime:
        @classmethod
        def now(cls, tz=None):
            return RealDateTime(2026, 12, 24, 6, 45, tzinfo=tz)

    monkeypatch.setattr(service, "datetime", MockDateTime)

    async def mock_weather(latitude, longitude, timezone):
        return {"current": {}, "hourly": {}}

    monkeypatch.setattr(service, "get_weather", mock_weather)
    monkeypatch.setattr(
        service,
        "format_forecast",
        lambda location, country, weather: "Test forecast",
    )

    captured = {}

    async def mock_delivery(
        location_id,
        morning_forecast_log_id,
        message,
        eligible_user_ids,
    ):
        captured["eligible_user_ids"] = eligible_user_ids
        return {
            "eligible_users": len(eligible_user_ids),
            "sent": 0,
            "failed": 0,
            "skipped": 0,
        }

    monkeypatch.setattr(
        service,
        "deliver_morning_forecast_to_subscribers",
        mock_delivery,
    )

    result = await service.run_morning_forecasts(
        force=False,
        dry_run=False,
    )

    assert captured["eligible_user_ids"] == {early_user_id}
    assert later_user_id not in captured["eligible_user_ids"]
    assert result["errors"] == []

    Base.metadata.drop_all(engine)
    engine.dispose()

@pytest.mark.asyncio
async def test_later_user_reuses_existing_daily_forecast(monkeypatch):
    from datetime import date
    from sqlalchemy import select
    from app.database.models import MorningForecastLog

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    monkeypatch.setattr(service, "engine", engine)

    with Session(engine) as session:
        location = MonitoredLocation(
            name="Pune",
            country="India",
            state="Maharashtra",
            latitude=18.5204,
            longitude=73.8567,
            timezone="Asia/Kolkata",
            is_active=True,
        )
        user_a = User(email="first-user@example.com")
        user_b = User(email="second-user@example.com")
        session.add_all([location, user_a, user_b])
        session.flush()

        session.add_all([
            UserLocation(user_id=user_a.id, location_id=location.id),
            UserLocation(user_id=user_b.id, location_id=location.id),
            NotificationPreference(
                user_id=user_a.id,
                morning_forecast=True,
                morning_time="06:30",
            ),
            NotificationPreference(
                user_id=user_b.id,
                morning_forecast=True,
                morning_time="07:00",
            ),
            TelegramUser(
                telegram_id=20001,
                chat_id=20001,
                user_id=user_a.id,
                is_active=True,
            ),
            TelegramUser(
                telegram_id=20002,
                chat_id=20002,
                user_id=user_b.id,
                is_active=True,
            ),
        ])
        session.commit()
        user_a_id = user_a.id
        user_b_id = user_b.id

    class MockDateTime:
        current_hour = 6
        current_minute = 45

        @classmethod
        def now(cls, tz=None):
            return RealDateTime(
                2026, 12, 24,
                cls.current_hour,
                cls.current_minute,
                tzinfo=tz,
            )

    monkeypatch.setattr(service, "datetime", MockDateTime)

    async def mock_weather(latitude, longitude, timezone):
        return {"current": {}, "hourly": {}}

    monkeypatch.setattr(service, "get_weather", mock_weather)
    monkeypatch.setattr(
        service,
        "format_forecast",
        lambda location, country, weather: "Daily forecast",
    )

    delivery_calls = []

    async def mock_delivery(
        location_id,
        morning_forecast_log_id,
        message,
        eligible_user_ids,
    ):
        delivery_calls.append({
            "log_id": morning_forecast_log_id,
            "users": set(eligible_user_ids),
        })
        return {
            "eligible_users": len(eligible_user_ids),
            "sent": len(eligible_user_ids),
            "failed": 0,
            "skipped": 0,
        }

    monkeypatch.setattr(
        service,
        "deliver_morning_forecast_to_subscribers",
        mock_delivery,
    )

    first = await service.run_morning_forecasts()
    MockDateTime.current_hour = 7
    MockDateTime.current_minute = 5
    second = await service.run_morning_forecasts()

    assert first["forecasts_generated"] == 1
    assert second["forecasts_generated"] == 0
    assert second["already_generated"] == 1

    assert delivery_calls[0]["users"] == {user_a_id}
    assert delivery_calls[1]["users"] == {user_a_id, user_b_id}
    assert delivery_calls[0]["log_id"] == delivery_calls[1]["log_id"]

    with Session(engine) as session:
        logs = session.scalars(
            select(MorningForecastLog)
        ).all()

    assert len(logs) == 1

    Base.metadata.drop_all(engine)
    engine.dispose()
