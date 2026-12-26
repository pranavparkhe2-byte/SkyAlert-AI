import pytest
from datetime import date

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database.models import (
    Base,
    User,
    MonitoredLocation,
    MorningForecastLog,
    NotificationLog,
)
from app.services import telegram_notification_service as service


@pytest.fixture
def isolated_db(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(engine)
    monkeypatch.setattr(service, "engine", engine)

    with Session(engine) as session:
        user = User(email="morning-test@example.com")
        location = MonitoredLocation(
            name="Pune",
            country="India",
            state="Maharashtra",
            latitude=18.5204,
            longitude=73.8567,
            timezone="Asia/Kolkata",
            is_active=True,
        )
        session.add_all([user, location])
        session.flush()

        forecast = MorningForecastLog(
            location_id=location.id,
            forecast_date=date(2026, 12, 26),
        )
        session.add(forecast)
        session.commit()

        ids = (user.id, forecast.id)

    yield engine, ids

    Base.metadata.drop_all(engine)
    engine.dispose()


def test_morning_notification_duplicate_prevention(isolated_db):
    engine, (user_id, forecast_id) = isolated_db

    service.create_morning_notification_if_missing(
        user_id, forecast_id, "Morning forecast"
    )
    service.create_morning_notification_if_missing(
        user_id, forecast_id, "Duplicate forecast"
    )

    with Session(engine) as session:
        rows = session.execute(
            select(NotificationLog).where(
                NotificationLog.user_id == user_id,
                NotificationLog.morning_forecast_log_id == forecast_id,
                NotificationLog.channel == "telegram",
            )
        ).scalars().all()

    assert len(rows) == 1
    assert rows[0].message == "Morning forecast"


def test_morning_notification_claim_is_atomic(isolated_db):
    engine, (user_id, forecast_id) = isolated_db

    service.create_morning_notification_if_missing(
        user_id, forecast_id, "Morning forecast"
    )

    first_claim = service.claim_morning_notification(user_id, forecast_id)
    second_claim = service.claim_morning_notification(user_id, forecast_id)

    assert first_claim == 1
    assert second_claim is None


def test_morning_notification_success_persists(isolated_db):
    engine, (user_id, forecast_id) = isolated_db

    service.create_morning_notification_if_missing(
        user_id, forecast_id, "Morning forecast"
    )

    attempts = service.claim_morning_notification(user_id, forecast_id)
    assert attempts == 1

    updated, retry_at = service.update_morning_notification_result(
        user_id=user_id,
        morning_forecast_log_id=forecast_id,
        attempts=attempts,
        status="sent",
    )

    assert updated is True
    assert retry_at is None

    with Session(engine) as session:
        row = session.execute(
            select(NotificationLog).where(
                NotificationLog.user_id == user_id,
                NotificationLog.morning_forecast_log_id == forecast_id,
            )
        ).scalar_one()

    assert row.status == "sent"
    assert row.attempts == 1
    assert row.delivered_at is not None

@pytest.mark.asyncio
async def test_delivery_reuses_original_saved_forecast(isolated_db, monkeypatch):
    engine, (user_id, forecast_id) = isolated_db
    sent_messages = []

    async def mock_send(chat_id, message):
        sent_messages.append(message)

    monkeypatch.setattr(service, "send_telegram_notification", mock_send)

    service.create_morning_notification_if_missing(
        user_id, forecast_id, "Original forecast"
    )

    result = await service.deliver_morning_forecast_to_one_subscriber(
        user_id=user_id,
        chat_id=123456,
        morning_forecast_log_id=forecast_id,
        message="Updated forecast",
    )

    assert result == "sent"
    assert sent_messages == ["Original forecast"]

    with Session(engine) as session:
        row = session.execute(
            select(NotificationLog).where(
                NotificationLog.user_id == user_id,
                NotificationLog.morning_forecast_log_id == forecast_id,
            )
        ).scalar_one()

    assert row.message == "Original forecast"
    assert row.status == "sent"
