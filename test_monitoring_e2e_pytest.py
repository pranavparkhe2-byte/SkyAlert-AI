import pytest
import pytest_asyncio

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database.models import (
    Base,
    User,
    MonitoredLocation,
    UserLocation,
    NotificationPreference,
    TelegramUser,
    WeatherAlert,
    NotificationLog,
)
from app.services import monitoring_service
from app.services import telegram_notification_service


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
def setup_test_data(test_engine):
    with Session(test_engine) as session:
        user = User(email="e2e_user@example.com")
        session.add(user)
        session.flush()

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
        session.flush()

        user_location = UserLocation(
            user_id=user.id,
            location_id=location.id,
            is_active=True,
        )

        preferences = NotificationPreference(
            user_id=user.id,
            rain_alerts=True,
            temperature_alerts=True,
            severe_weather_alerts=True,
            humidity_alerts=True,
            wind_alerts=True,
            rain_probability_threshold=60,
        )

        telegram_user = TelegramUser(
            telegram_id=987654321,
            chat_id=987654321,
            username="e2e_test_user",
            user_id=user.id,
            is_active=True,
        )

        session.add_all([
            user_location,
            preferences,
            telegram_user,
        ])
        session.commit()

        return {
            "user_id": user.id,
            "location_id": location.id,
        }


@pytest.mark.asyncio
async def test_weather_monitoring_end_to_end(
    test_engine,
    setup_test_data,
    monkeypatch,
):
    monkeypatch.setattr(
        monitoring_service,
        "engine",
        test_engine,
    )

    monkeypatch.setattr(
        telegram_notification_service,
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
            "precipitation_probability": [90, 80, 70],
        },
    }

    async def mock_get_weather(latitude, longitude, timezone):
        return weather_data

    sent_messages = []

    async def mock_send_telegram_notification(chat_id, message):
        sent_messages.append({
            "chat_id": chat_id,
            "message": message,
        })
        return {"ok": True}

    monkeypatch.setattr(
        monitoring_service,
        "get_weather",
        mock_get_weather,
    )

    monkeypatch.setattr(
        telegram_notification_service,
        "send_telegram_notification",
        mock_send_telegram_notification,
    )

    # First monitoring run
    first_result = await monitoring_service.run_weather_monitoring(
        dry_run=False
    )

    assert first_result["locations_checked"] == 1
    assert first_result["alerts_detected"] == 1
    assert first_result["alerts_saved"] == 1
    assert first_result["notifications_queued"] == 1
    assert first_result["notifications_skipped"] == 0
    assert first_result["errors"] == []

    assert len(sent_messages) == 0
    # Telegram delivery is handled by the independent retry worker.
    # Message content is stored in the notification queue.

    with Session(test_engine) as session:
        alerts = session.scalars(
            select(WeatherAlert)
        ).all()

        logs = session.scalars(
            select(NotificationLog)
        ).all()

        assert len(alerts) == 1
        assert alerts[0].alert_type == "rain"

        assert len(logs) == 1
        assert logs[0].status == "pending"
        assert logs[0].channel == "telegram"
        assert logs[0].user_id == setup_test_data["user_id"]

    # Second monitoring run: duplicate prevention
    second_result = await monitoring_service.run_weather_monitoring(
        dry_run=False
    )

    assert second_result["locations_checked"] == 1
    assert second_result["alerts_detected"] == 1
    assert second_result["alerts_saved"] == 0
    assert second_result["notifications_queued"] == 0
    assert second_result["notifications_skipped"] == 1
    assert second_result["errors"] == []

    assert len(sent_messages) == 0

    with Session(test_engine) as session:
        alerts = session.scalars(
            select(WeatherAlert)
        ).all()

        logs = session.scalars(
            select(NotificationLog)
        ).all()

        assert len(alerts) == 1
        assert len(logs) == 1

@pytest.mark.asyncio
async def test_telegram_delivery_failure_is_logged(
    test_engine,
    setup_test_data,
    monkeypatch,
):
    monkeypatch.setattr(
        monitoring_service,
        "engine",
        test_engine,
    )

    monkeypatch.setattr(
        telegram_notification_service,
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
            "precipitation_probability": [90, 80, 70],
        },
    }

    async def mock_get_weather(latitude, longitude, timezone):
        return weather_data

    async def mock_send_telegram_notification(chat_id, message):
        raise RuntimeError("Simulated Telegram delivery failure")

    monkeypatch.setattr(
        monitoring_service,
        "get_weather",
        mock_get_weather,
    )

    monkeypatch.setattr(
        telegram_notification_service,
        "send_telegram_notification",
        mock_send_telegram_notification,
    )

    result = await monitoring_service.run_weather_monitoring(
        dry_run=False
    )

    assert result["locations_checked"] == 1
    assert result["alerts_detected"] == 1
    assert result["alerts_saved"] == 1
    assert result["notifications_queued"] == 1
    assert result["notifications_skipped"] == 0
    assert result["errors"] == []

    with Session(test_engine) as session:
        alerts = session.scalars(
            select(WeatherAlert)
        ).all()

        logs = session.scalars(
            select(NotificationLog)
        ).all()

        assert len(alerts) == 1
        assert alerts[0].alert_type == "rain"

        assert len(logs) == 1
        assert logs[0].status == "pending"
        assert logs[0].channel == "telegram"
        assert logs[0].error_message is None

@pytest.mark.asyncio
async def test_multi_user_notification_isolation(
    test_engine,
    setup_test_data,
    monkeypatch,
):
    monkeypatch.setattr(
        monitoring_service,
        "engine",
        test_engine,
    )

    monkeypatch.setattr(
        telegram_notification_service,
        "engine",
        test_engine,
    )

    # Create User B with rain alerts disabled
    with Session(test_engine) as session:
        user_b = User(email="e2e_user_b@example.com")
        session.add(user_b)
        session.flush()

        user_b_id = user_b.id

        session.add_all([
            UserLocation(
                user_id=user_b_id,
                location_id=setup_test_data["location_id"],
                is_active=True,
            ),
            NotificationPreference(
                user_id=user_b_id,
                rain_alerts=False,
            ),
            TelegramUser(
                telegram_id=987654322,
                chat_id=987654322,
                username="e2e_test_user_b",
                user_id=user_b_id,
                is_active=True,
            ),
        ])

        session.commit()

    weather_data = {
        "current": {
            "temperature_2m": 25,
            "relative_humidity_2m": 50,
            "wind_speed_10m": 10,
            "weather_code": 0,
        },
        "hourly": {
            "precipitation_probability": [90, 80, 70],
        },
    }

    async def mock_get_weather(latitude, longitude, timezone):
        return weather_data

    sent_messages = []

    async def mock_send_telegram_notification(chat_id, message):
        sent_messages.append({
            "chat_id": chat_id,
            "message": message,
        })
        return {"ok": True}

    monkeypatch.setattr(
        monitoring_service,
        "get_weather",
        mock_get_weather,
    )

    monkeypatch.setattr(
        telegram_notification_service,
        "send_telegram_notification",
        mock_send_telegram_notification,
    )

    result = await monitoring_service.run_weather_monitoring(
        dry_run=False
    )

    # Monitoring summary
    assert result["locations_checked"] == 1
    assert result["alerts_detected"] == 1
    assert result["alerts_saved"] == 1
    assert result["notifications_queued"] == 1
    assert result["notifications_skipped"] == 0
    assert result["errors"] == []

    # Only User A should receive notification
    assert len(sent_messages) == 0
    # Telegram delivery is handled by the independent worker.

    with Session(test_engine) as session:
        logs = session.scalars(
            select(NotificationLog)
        ).all()

        assert len(logs) == 1
        assert logs[0].user_id == setup_test_data["user_id"]
        assert logs[0].user_id != user_b_id
        assert logs[0].status == "pending"

