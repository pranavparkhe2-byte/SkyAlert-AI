from pathlib import Path
import os
from uuid import uuid4
from datetime import date

import pytest
from dotenv import load_dotenv
from sqlalchemy import URL, create_engine, select
from sqlalchemy.orm import Session

from app.database.models import (
    Base,
    User,
    TelegramUser,
    MonitoredLocation,
    UserLocation,
    NotificationPreference,
    WeatherAlert,
    MorningForecastLog,
    NotificationLog,
)
from app.services import telegram_notification_service as service


@pytest.fixture
def test_engine(monkeypatch):
    load_dotenv(dotenv_path=Path.cwd() / ".env")

    test_url = URL.create(
        drivername="postgresql+psycopg",
        username=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host="127.0.0.1",
        port=int(os.getenv("DB_PORT", "5432")),
        database="skyalert_test",
    )

    test_db = create_engine(test_url, pool_pre_ping=True)

    if test_db.url.database != "skyalert_test":
        raise RuntimeError("Unsafe database target. Tests aborted.")

    Base.metadata.create_all(test_db)
    monkeypatch.setattr(service, "engine", test_db)

    yield test_db

    test_db.dispose()


@pytest.fixture
def queue_records(test_engine):
    unique = uuid4().hex[:12]

    with Session(test_engine) as session:
        user = User(email=f"queue_{unique}@example.com")

        location = MonitoredLocation(
            name=f"Queue City {unique}",
            country="India",
            state="Maharashtra",
            latitude=18.5204,
            longitude=73.8567,
            timezone="Asia/Kolkata",
        )

        session.add_all([user, location])
        session.flush()

        telegram_user = TelegramUser(
            telegram_id=910000000 + int(unique[:8], 16),
            chat_id=810000000 + int(unique[:8], 16),
            user_id=user.id,
        )

        user_location = UserLocation(
            user_id=user.id,
            location_id=location.id,
            is_active=True,
        )

        preference = NotificationPreference(
            user_id=user.id,
            morning_forecast=True,
            rain_alerts=True,
        )

        alert = WeatherAlert(
            location_id=location.id,
            alert_type="rain",
            severity="moderate",
            message="Queue test alert",
        )

        session.add_all([
            telegram_user,
            user_location,
            preference,
            alert,
        ])
        session.flush()

        morning_log = MorningForecastLog(
            location_id=location.id,
            forecast_date=date.today(),
        )

        session.add(morning_log)
        session.commit()

        result = {
            "user_id": user.id,
            "location_id": location.id,
            "alert_id": alert.id,
            "morning_log_id": morning_log.id,
        }

    yield result

    with Session(test_engine) as session:
        session.query(NotificationLog).filter_by(
            user_id=result["user_id"]
        ).delete(synchronize_session=False)

        session.query(TelegramUser).filter_by(
            user_id=result["user_id"]
        ).delete(synchronize_session=False)

        session.query(UserLocation).filter_by(
            user_id=result["user_id"]
        ).delete(synchronize_session=False)

        session.query(NotificationPreference).filter_by(
            user_id=result["user_id"]
        ).delete(synchronize_session=False)

        session.query(MorningForecastLog).filter_by(
            location_id=result["location_id"]
        ).delete(synchronize_session=False)

        session.query(WeatherAlert).filter_by(
            id=result["alert_id"]
        ).delete(synchronize_session=False)

        session.query(User).filter_by(
            id=result["user_id"]
        ).delete(synchronize_session=False)

        session.query(MonitoredLocation).filter_by(
            id=result["location_id"]
        ).delete(synchronize_session=False)

        session.commit()


def test_alert_notification_is_queued(
    test_engine,
    queue_records,
):
    result = service.queue_alert_notifications(
        location_id=queue_records["location_id"],
        alert_id=queue_records["alert_id"],
        alert_type="rain",
        message="Rain alert queue test",
        eligible_user_ids=[queue_records["user_id"]],
    )

    assert result["eligible_users"] == 1
    assert result["queued"] == 1
    assert result["skipped"] == 0

    with Session(test_engine) as session:
        rows = session.scalars(
            select(NotificationLog).where(
                NotificationLog.user_id == queue_records["user_id"],
                NotificationLog.alert_id == queue_records["alert_id"],
            )
        ).all()

        assert len(rows) == 1
        assert rows[0].status == "pending"
        assert rows[0].channel == "telegram"
        assert rows[0].message == "Rain alert queue test"


def test_duplicate_alert_is_not_queued_again(
    test_engine,
    queue_records,
):
    kwargs = {
        "location_id": queue_records["location_id"],
        "alert_id": queue_records["alert_id"],
        "alert_type": "rain",
        "message": "Duplicate alert test",
        "eligible_user_ids": [queue_records["user_id"]],
    }

    first = service.queue_alert_notifications(**kwargs)
    second = service.queue_alert_notifications(**kwargs)

    assert first["queued"] == 1
    assert second["queued"] == 0
    assert second["skipped"] == 1

    with Session(test_engine) as session:
        rows = session.scalars(
            select(NotificationLog).where(
                NotificationLog.user_id == queue_records["user_id"],
                NotificationLog.alert_id == queue_records["alert_id"],
            )
        ).all()

        assert len(rows) == 1


def test_disabled_rain_preference_skips_alert(
    test_engine,
    queue_records,
):
    with Session(test_engine) as session:
        preference = session.scalar(
            select(NotificationPreference).where(
                NotificationPreference.user_id == queue_records["user_id"]
            )
        )
        preference.rain_alerts = False
        session.commit()

    result = service.queue_alert_notifications(
        location_id=queue_records["location_id"],
        alert_id=queue_records["alert_id"],
        alert_type="rain",
        message="Disabled preference test",
        eligible_user_ids=[queue_records["user_id"]],
    )

    assert result["queued"] == 0

    with Session(test_engine) as session:
        rows = session.scalars(
            select(NotificationLog).where(
                NotificationLog.user_id == queue_records["user_id"],
                NotificationLog.alert_id == queue_records["alert_id"],
            )
        ).all()

        assert rows == []


def test_morning_forecast_is_queued(
    test_engine,
    queue_records,
):
    result = service.queue_morning_forecast_notifications(
        location_id=queue_records["location_id"],
        morning_forecast_log_id=queue_records["morning_log_id"],
        message="Morning forecast queue test",
        eligible_user_ids=[queue_records["user_id"]],
    )

    assert result["eligible_users"] == 1
    assert result["queued"] == 1
    assert result["skipped"] == 0

    with Session(test_engine) as session:
        rows = session.scalars(
            select(NotificationLog).where(
                NotificationLog.user_id == queue_records["user_id"],
                NotificationLog.morning_forecast_log_id
                == queue_records["morning_log_id"],
            )
        ).all()

        assert len(rows) == 1
        assert rows[0].status == "pending"
        assert rows[0].alert_id is None
        assert rows[0].message == "Morning forecast queue test"


def test_duplicate_morning_forecast_is_not_queued_again(
    test_engine,
    queue_records,
):
    kwargs = {
        "location_id": queue_records["location_id"],
        "morning_forecast_log_id": queue_records["morning_log_id"],
        "message": "Duplicate morning forecast test",
        "eligible_user_ids": [queue_records["user_id"]],
    }

    first = service.queue_morning_forecast_notifications(**kwargs)
    second = service.queue_morning_forecast_notifications(**kwargs)

    assert first["queued"] == 1
    assert second["queued"] == 0
    assert second["skipped"] == 1

    with Session(test_engine) as session:
        rows = session.scalars(
            select(NotificationLog).where(
                NotificationLog.user_id == queue_records["user_id"],
                NotificationLog.morning_forecast_log_id
                == queue_records["morning_log_id"],
            )
        ).all()

        assert len(rows) == 1


def test_disabled_morning_preference_skips_forecast(
    test_engine,
    queue_records,
):
    with Session(test_engine) as session:
        preference = session.scalar(
            select(NotificationPreference).where(
                NotificationPreference.user_id == queue_records["user_id"]
            )
        )
        preference.morning_forecast = False
        session.commit()

    result = service.queue_morning_forecast_notifications(
        location_id=queue_records["location_id"],
        morning_forecast_log_id=queue_records["morning_log_id"],
        message="Disabled morning preference test",
        eligible_user_ids=[queue_records["user_id"]],
    )

    assert result["queued"] == 0

    with Session(test_engine) as session:
        rows = session.scalars(
            select(NotificationLog).where(
                NotificationLog.user_id == queue_records["user_id"],
                NotificationLog.morning_forecast_log_id
                == queue_records["morning_log_id"],
            )
        ).all()

        assert rows == []
