import pytest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database.models import Base, User, MonitoredLocation, UserLocation, NotificationPreference, TelegramUser, WeatherAlert
import app.services.monitoring_service as monitoring_service


@pytest.fixture
def test_db(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(
        engine,
        tables=[
            User.__table__,
            MonitoredLocation.__table__,
            WeatherAlert.__table__,
            UserLocation.__table__,
            NotificationPreference.__table__,
            TelegramUser.__table__,
        ],
    )

    monkeypatch.setattr(monitoring_service, "engine", engine)

    yield engine

    Base.metadata.drop_all(
        engine,
        tables=[
            WeatherAlert.__table__,
            UserLocation.__table__,
            NotificationPreference.__table__,
            TelegramUser.__table__,
            MonitoredLocation.__table__,
            User.__table__,
        ],
    )
    engine.dispose()


@pytest.mark.asyncio
async def test_monitoring_with_no_subscribed_locations(test_db):
    result = await monitoring_service.run_weather_monitoring()

    assert result["locations_checked"] == 0
    assert result["alerts_detected"] == 0
    assert result["alerts_saved"] == 0
    assert result["notifications_sent"] == 0
    assert result["dry_run"] is True
    assert result["errors"] == []

@pytest.mark.asyncio
async def test_monitoring_checks_subscribed_location(test_db, monkeypatch):
    with Session(test_db) as session:
        user = User(email="monitor.test@example.com")
        session.add(user)
        session.flush()

        location = MonitoredLocation(
            name="Pune",
            country="India",
            state="Maharashtra",
            latitude=18.5204,
            longitude=73.8567,
            timezone="Asia/Kolkata",
        )
        session.add(location)
        session.flush()

        session.add(
            UserLocation(
                user_id=user.id,
                location_id=location.id,
                is_active=True,
            )
        )
        session.commit()

    weather_calls = []

    async def fake_get_weather(latitude, longitude, timezone):
        weather_calls.append((latitude, longitude, timezone))
        return {"current": {}, "hourly": {}, "daily": {}}

    def fake_evaluate(*args, **kwargs):
        return {"alerts": [], "alert_count": 0}

    monkeypatch.setattr(monitoring_service, "get_weather", fake_get_weather)
    monkeypatch.setattr(
        monitoring_service,
        "evaluate_personalized_weather_alerts",
        fake_evaluate,
    )

    result = await monitoring_service.run_weather_monitoring()

    print("\nMONITORING RESULT:", result)
    assert result["locations_checked"] == 1
    assert len(weather_calls) == 1
    assert weather_calls[0] == (18.5204, 73.8567, "Asia/Kolkata")
    assert result["errors"] == []




@pytest.mark.asyncio
async def test_monitoring_dry_run_does_not_send_notifications(
    test_db, monkeypatch
):
    with Session(test_db) as session:
        user = User(email="dryrun.test@example.com")
        session.add(user)
        session.flush()

        location = MonitoredLocation(
            name="Pune",
            country="India",
            state="Maharashtra",
            latitude=18.5204,
            longitude=73.8567,
            timezone="Asia/Kolkata",
        )
        session.add(location)
        session.flush()

        session.add(UserLocation(
            user_id=user.id,
            location_id=location.id,
            is_active=True,
        ))
        session.add(NotificationPreference(user_id=user.id))
        session.add(TelegramUser(
            user_id=user.id,
            telegram_id=123456789,
            chat_id=123456789,
            username="test_user",
            is_active=True,
        ))
        session.commit()

    async def fake_get_weather(*args, **kwargs):
        return {"current": {}, "hourly": {}, "daily": {}}

    def fake_evaluate(*args, **kwargs):
        return {
            "alerts": [{
                "type": "rain",
                "severity": "warning",
                "message": "Heavy rain expected in Pune",
            }],
            "alert_count": 1,
        }

    async def fake_delivery(**kwargs):
        raise AssertionError("Telegram delivery must not run in dry-run mode")

    monkeypatch.setattr(monitoring_service, "get_weather", fake_get_weather)
    monkeypatch.setattr(
        monitoring_service,
        "evaluate_personalized_weather_alerts",
        fake_evaluate,
    )
    monkeypatch.setattr(
        monitoring_service,
        "deliver_alert_to_subscribers",
        fake_delivery,
    )

    result = await monitoring_service.run_weather_monitoring(dry_run=True)

    assert result["locations_checked"] == 1
    assert result["alerts_detected"] == 1
    assert result["alerts_saved"] == 1
    assert result["notifications_sent"] == 0
    assert result["errors"] == []



@pytest.mark.asyncio
async def test_monitoring_reuses_existing_recent_alert(test_db, monkeypatch):
    with Session(test_db) as session:
        user = User(email="duplicate.test@example.com")
        session.add(user)
        session.flush()

        location = MonitoredLocation(
            name="Pune",
            country="India",
            state="Maharashtra",
            latitude=18.5204,
            longitude=73.8567,
            timezone="Asia/Kolkata",
        )
        session.add(location)
        session.flush()

        session.add(UserLocation(
            user_id=user.id,
            location_id=location.id,
            is_active=True,
        ))
        session.add(NotificationPreference(user_id=user.id))

        existing_alert = WeatherAlert(
            location_id=location.id,
            alert_type="rain",
            severity="warning",
            message="Existing rain alert",
        )
        session.add(existing_alert)
        session.commit()

        existing_alert_id = existing_alert.id

    async def fake_get_weather(*args, **kwargs):
        return {"current": {}, "hourly": {}, "daily": {}}

    def fake_evaluate(*args, **kwargs):
        return {
            "alerts": [{
                "type": "rain",
                "severity": "warning",
                "message": "New rain alert",
            }],
            "alert_count": 1,
        }

    monkeypatch.setattr(monitoring_service, "get_weather", fake_get_weather)
    monkeypatch.setattr(
        monitoring_service,
        "evaluate_personalized_weather_alerts",
        fake_evaluate,
    )

    result = await monitoring_service.run_weather_monitoring(dry_run=True)

    with Session(test_db) as session:
        alerts = session.query(WeatherAlert).filter_by(
            location_id=1,
            alert_type="rain",
        ).all()

    assert result["alerts_detected"] == 1
    assert result["alerts_saved"] == 0
    assert len(alerts) == 1
    assert alerts[0].id == existing_alert_id
    assert result["errors"] == []

@pytest.mark.asyncio
async def test_monitoring_continues_after_location_error(test_db, monkeypatch):
    with Session(test_db) as session:
        user = User(email="error.test@example.com")
        session.add(user)
        session.flush()

        locations = [
            MonitoredLocation(
                name="Pune",
                country="India",
                state="Maharashtra",
                latitude=18.5204,
                longitude=73.8567,
                timezone="Asia/Kolkata",
            ),
            MonitoredLocation(
                name="Mumbai",
                country="India",
                state="Maharashtra",
                latitude=19.0760,
                longitude=72.8777,
                timezone="Asia/Kolkata",
            ),
        ]

        session.add_all(locations)
        session.flush()

        for location in locations:
            session.add(UserLocation(
                user_id=user.id,
                location_id=location.id,
                is_active=True,
            ))

        session.add(NotificationPreference(user_id=user.id))
        session.commit()

    weather_calls = []

    async def fake_get_weather(latitude, longitude, timezone):
        weather_calls.append(latitude)

        if latitude == 18.5204:
            raise RuntimeError("Simulated weather API failure")

        return {"current": {}, "hourly": {}, "daily": {}}

    def fake_evaluate(*args, **kwargs):
        return {"alerts": [], "alert_count": 0}

    monkeypatch.setattr(monitoring_service, "get_weather", fake_get_weather)
    monkeypatch.setattr(
        monitoring_service,
        "evaluate_personalized_weather_alerts",
        fake_evaluate,
    )

    result = await monitoring_service.run_weather_monitoring(dry_run=True)

    assert len(weather_calls) == 2
    assert result["locations_checked"] == 1
    assert len(result["errors"]) == 1
    assert result["errors"][0]["location"] == "Pune"

@pytest.mark.asyncio
async def test_monitoring_ignores_inactive_subscriptions(test_db, monkeypatch):
    with Session(test_db) as session:
        user = User(email="inactive.test@example.com")
        session.add(user)
        session.flush()

        location = MonitoredLocation(
            name="Pune",
            country="India",
            state="Maharashtra",
            latitude=18.5204,
            longitude=73.8567,
            timezone="Asia/Kolkata",
        )
        session.add(location)
        session.flush()

        session.add(UserLocation(
            user_id=user.id,
            location_id=location.id,
            is_active=False,
        ))
        session.commit()

    weather_calls = []

    async def fake_get_weather(*args, **kwargs):
        weather_calls.append(args)
        return {"current": {}, "hourly": {}, "daily": {}}

    monkeypatch.setattr(monitoring_service, "get_weather", fake_get_weather)

    result = await monitoring_service.run_weather_monitoring()

    assert result["locations_checked"] == 0
    assert weather_calls == []
    assert result["errors"] == []

@pytest.mark.asyncio
async def test_monitoring_delivers_only_to_eligible_linked_users(
    test_db, monkeypatch
):
    with Session(test_db) as session:
        user = User(email="linked.test@example.com")
        session.add(user)
        session.flush()

        location = MonitoredLocation(
            name="Pune",
            country="India",
            state="Maharashtra",
            latitude=18.5204,
            longitude=73.8567,
            timezone="Asia/Kolkata",
        )
        session.add(location)
        session.flush()

        session.add(UserLocation(
            user_id=user.id,
            location_id=location.id,
            is_active=True,
        ))
        session.add(NotificationPreference(user_id=user.id))
        session.add(TelegramUser(
            user_id=user.id,
            telegram_id=123456789,
            chat_id=123456789,
            username="linked_test",
            is_active=True,
        ))
        session.commit()

    async def fake_get_weather(*args, **kwargs):
        return {"current": {}, "hourly": {}, "daily": {}}

    def fake_evaluate(*args, **kwargs):
        return {
            "alerts": [{
                "type": "rain",
                "severity": "warning",
                "message": "Rain expected in Pune",
            }],
            "alert_count": 1,
        }

    delivery_calls = []

    async def fake_delivery(**kwargs):
        delivery_calls.append(kwargs)
        return {"sent": 1, "failed": 0, "skipped": 0}

    monkeypatch.setattr(monitoring_service, "get_weather", fake_get_weather)
    monkeypatch.setattr(
        monitoring_service,
        "evaluate_personalized_weather_alerts",
        fake_evaluate,
    )
    monkeypatch.setattr(
        monitoring_service,
        "deliver_alert_to_subscribers",
        fake_delivery,
    )

    result = await monitoring_service.run_weather_monitoring(dry_run=False)

    assert len(delivery_calls) == 1
    assert delivery_calls[0]["eligible_user_ids"] == {1}
    assert result["notifications_sent"] == 1
    assert result["notifications_failed"] == 0
    assert result["errors"] == []

@pytest.mark.asyncio
async def test_monitoring_skips_unlinked_telegram_users(test_db, monkeypatch):
    with Session(test_db) as session:
        user = User(email="unlinked.test@example.com")
        session.add(user)
        session.flush()

        location = MonitoredLocation(
            name="Pune",
            country="India",
            state="Maharashtra",
            latitude=18.5204,
            longitude=73.8567,
            timezone="Asia/Kolkata",
        )
        session.add(location)
        session.flush()

        session.add(UserLocation(
            user_id=user.id,
            location_id=location.id,
            is_active=True,
        ))
        session.add(NotificationPreference(user_id=user.id))
        session.commit()

    async def fake_get_weather(*args, **kwargs):
        return {"current": {}, "hourly": {}, "daily": {}}

    def fake_evaluate(*args, **kwargs):
        return {
            "alerts": [{
                "type": "rain",
                "severity": "warning",
                "message": "Rain expected in Pune",
            }],
            "alert_count": 1,
        }

    delivery_calls = []

    async def fake_delivery(**kwargs):
        delivery_calls.append(kwargs)
        return {"sent": 0, "failed": 0, "skipped": 0}

    monkeypatch.setattr(monitoring_service, "get_weather", fake_get_weather)
    monkeypatch.setattr(
        monitoring_service,
        "evaluate_personalized_weather_alerts",
        fake_evaluate,
    )
    monkeypatch.setattr(
        monitoring_service,
        "deliver_alert_to_subscribers",
        fake_delivery,
    )

    result = await monitoring_service.run_weather_monitoring(dry_run=False)

    assert delivery_calls == []
    assert result["alerts_detected"] == 1
    assert result["alerts_saved"] == 1
    assert result["notifications_sent"] == 0
    assert result["errors"] == []

@pytest.mark.asyncio
async def test_monitoring_skips_inactive_telegram_accounts(test_db, monkeypatch):
    with Session(test_db) as session:
        user = User(email="inactive.telegram@example.com")
        session.add(user)
        session.flush()

        location = MonitoredLocation(
            name="Pune",
            country="India",
            state="Maharashtra",
            latitude=18.5204,
            longitude=73.8567,
            timezone="Asia/Kolkata",
        )
        session.add(location)
        session.flush()

        session.add(UserLocation(
            user_id=user.id,
            location_id=location.id,
            is_active=True,
        ))
        session.add(NotificationPreference(user_id=user.id))
        session.add(TelegramUser(
            user_id=user.id,
            telegram_id=987654321,
            chat_id=987654321,
            username="inactive_test",
            is_active=False,
        ))
        session.commit()

    async def fake_get_weather(*args, **kwargs):
        return {"current": {}, "hourly": {}, "daily": {}}

    def fake_evaluate(*args, **kwargs):
        return {
            "alerts": [{
                "type": "rain",
                "severity": "warning",
                "message": "Rain expected in Pune",
            }],
            "alert_count": 1,
        }

    delivery_calls = []

    async def fake_delivery(**kwargs):
        delivery_calls.append(kwargs)
        return {"sent": 0, "failed": 0, "skipped": 0}

    monkeypatch.setattr(monitoring_service, "get_weather", fake_get_weather)
    monkeypatch.setattr(
        monitoring_service,
        "evaluate_personalized_weather_alerts",
        fake_evaluate,
    )
    monkeypatch.setattr(
        monitoring_service,
        "deliver_alert_to_subscribers",
        fake_delivery,
    )

    result = await monitoring_service.run_weather_monitoring(dry_run=False)

    assert delivery_calls == []
    assert result["alerts_detected"] == 1
    assert result["notifications_sent"] == 0
    assert result["errors"] == []

@pytest.mark.asyncio
async def test_monitoring_respects_disabled_temperature_alerts(
    test_db, monkeypatch
):
    with Session(test_db) as session:
        user = User(email="preference.test@example.com")
        session.add(user)
        session.flush()

        location = MonitoredLocation(
            name="Pune",
            country="India",
            state="Maharashtra",
            latitude=18.5204,
            longitude=73.8567,
            timezone="Asia/Kolkata",
        )
        session.add(location)
        session.flush()

        session.add(UserLocation(
            user_id=user.id,
            location_id=location.id,
            is_active=True,
        ))

        session.add(NotificationPreference(
            user_id=user.id,
            rain_alerts=True,
            temperature_alerts=False,
        ))

        session.add(TelegramUser(
            user_id=user.id,
            telegram_id=456789123,
            chat_id=456789123,
            username="preference_test",
            is_active=True,
        ))
        session.commit()

    async def fake_get_weather(*args, **kwargs):
        return {"current": {}, "hourly": {}, "daily": {}}

    def fake_evaluate(weather, city, country, preferences):
        assert preferences["temperature_alerts"] is False
        assert preferences["rain_alerts"] is True

        return {"alerts": [], "alert_count": 0}

    delivery_calls = []

    async def fake_delivery(**kwargs):
        delivery_calls.append(kwargs)
        return {"sent": 1, "failed": 0, "skipped": 0}

    monkeypatch.setattr(monitoring_service, "get_weather", fake_get_weather)
    monkeypatch.setattr(
        monitoring_service,
        "evaluate_personalized_weather_alerts",
        fake_evaluate,
    )
    monkeypatch.setattr(
        monitoring_service,
        "deliver_alert_to_subscribers",
        fake_delivery,
    )

    result = await monitoring_service.run_weather_monitoring(dry_run=False)

    assert delivery_calls == []
    assert result["alerts_detected"] == 0
    assert result["notifications_sent"] == 0
    assert result["errors"] == []
