from pathlib import Path
import os
from datetime import datetime, timedelta, timezone
from threading import Barrier
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from dotenv import load_dotenv
from sqlalchemy import URL, create_engine, select, update, delete
from sqlalchemy.orm import Session

from app.database.models import (
    Base,
    User,
    MonitoredLocation,
    WeatherAlert,
    NotificationLog,
)
from app.services import telegram_notification_service as notification_service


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

    engine = create_engine(test_url, pool_pre_ping=True)

    if engine.url.database != "skyalert_test":
        raise RuntimeError("Unsafe database target. Tests aborted.")

    Base.metadata.create_all(engine)
    monkeypatch.setattr(notification_service, "engine", engine)

    yield engine

    engine.dispose()


@pytest.fixture
def test_records(test_engine):
    unique = uuid4().hex[:12]

    with Session(test_engine) as session:
        user = User(email=f"notification_{unique}@example.com")
        location = MonitoredLocation(
            name=f"Test City {unique}",
            country="India",
            state="Maharashtra",
            latitude=18.5204,
            longitude=73.8567,
            timezone="Asia/Kolkata",
        )

        session.add_all([user, location])
        session.flush()

        alert = WeatherAlert(
            location_id=location.id,
            alert_type="rain",
            severity="moderate",
            message="Test rain alert",
        )

        session.add(alert)
        session.commit()

        records = {
            "user_id": user.id,
            "location_id": location.id,
            "alert_id": alert.id,
        }

    yield records

    with Session(test_engine) as session:
        session.execute(
            delete(NotificationLog).where(
                NotificationLog.user_id == records["user_id"]
            )
        )
        session.execute(
            delete(WeatherAlert).where(
                WeatherAlert.id == records["alert_id"]
            )
        )
        session.execute(
            delete(User).where(User.id == records["user_id"])
        )
        session.execute(
            delete(MonitoredLocation).where(
                MonitoredLocation.id == records["location_id"]
            )
        )
        session.commit()


def test_duplicate_notification_is_prevented(test_engine, test_records):
    user_id = test_records["user_id"]
    alert_id = test_records["alert_id"]

    notification_service.create_notification_if_missing(
        user_id, alert_id, "Test notification"
    )
    notification_service.create_notification_if_missing(
        user_id, alert_id, "Test notification duplicate"
    )

    with Session(test_engine) as session:
        rows = session.execute(
            select(NotificationLog).where(
                NotificationLog.user_id == user_id,
                NotificationLog.alert_id == alert_id,
                NotificationLog.channel == "telegram",
            )
        ).scalars().all()

    assert len(rows) == 1
    assert rows[0].attempts == 0


def test_only_one_concurrent_worker_can_claim(
    test_engine, test_records
):
    user_id = test_records["user_id"]
    alert_id = test_records["alert_id"]

    notification_service.create_notification_if_missing(
        user_id, alert_id, "Concurrent test"
    )

    barrier = Barrier(2)

    def worker():
        barrier.wait()
        return notification_service.claim_notification(
            user_id, alert_id
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: worker(), range(2)))

    assert results.count(1) == 1
    assert results.count(None) == 1


def test_retry_waits_until_next_retry_time(
    test_engine, test_records
):
    user_id = test_records["user_id"]
    alert_id = test_records["alert_id"]

    notification_service.create_notification_if_missing(
        user_id, alert_id, "Retry test"
    )

    first_attempt = notification_service.claim_notification(
        user_id, alert_id
    )
    assert first_attempt == 1

    updated, retry_at = notification_service.update_notification_result(
        user_id=user_id,
        alert_id=alert_id,
        attempts=1,
        status="failed",
        error_message="Simulated failure",
    )

    assert updated is True
    assert retry_at is not None
    assert notification_service.claim_notification(
        user_id, alert_id
    ) is None

    with Session(test_engine) as session:
        session.execute(
            update(NotificationLog)
            .where(
                NotificationLog.user_id == user_id,
                NotificationLog.alert_id == alert_id,
                NotificationLog.channel == "telegram",
            )
            .values(
                next_retry_at=datetime.now(timezone.utc)
                - timedelta(seconds=1)
            )
        )
        session.commit()

    second_attempt = notification_service.claim_notification(
        user_id, alert_id
    )
    assert second_attempt == 2


def test_crashed_final_attempt_is_recovered(
    test_engine, test_records
):
    user_id = test_records["user_id"]
    alert_id = test_records["alert_id"]

    with Session(test_engine) as session:
        session.add(
            NotificationLog(
                user_id=user_id,
                alert_id=alert_id,
                channel="telegram",
                status="pending",
                message="Final attempt crash test",
                attempts=notification_service.MAX_ATTEMPTS,
                claimed_at=(
                    datetime.now(timezone.utc)
                    - timedelta(seconds=notification_service.CLAIM_TIMEOUT_SECONDS + 10)
                ),
            )
        )
        session.commit()

    recovery_result = notification_service.claim_notification(
        user_id, alert_id
    )

    assert recovery_result == -1

    with Session(test_engine) as session:
        log = session.execute(
            select(NotificationLog).where(
                NotificationLog.user_id == user_id,
                NotificationLog.alert_id == alert_id,
                NotificationLog.channel == "telegram",
            )
        ).scalar_one()

        assert log.status == "failed"
        assert log.attempts == notification_service.MAX_ATTEMPTS
        assert log.claimed_at is None
        assert log.next_retry_at is None

    assert notification_service.claim_notification(
        user_id, alert_id
    ) is None


def test_notifications_are_isolated_between_users(
    test_engine, test_records
):
    user_a = test_records["user_id"]
    alert_id = test_records["alert_id"]

    with Session(test_engine) as session:
        user_b = User(email=f"second_{uuid4().hex[:12]}@example.com")
        session.add(user_b)
        session.commit()
        user_b_id = user_b.id

    try:
        notification_service.create_notification_if_missing(
            user_a, alert_id, "User A notification"
        )
        notification_service.create_notification_if_missing(
            user_b_id, alert_id, "User B notification"
        )

        assert notification_service.claim_notification(
            user_a, alert_id
        ) == 1

        assert notification_service.claim_notification(
            user_b_id, alert_id
        ) == 1

        with Session(test_engine) as session:
            rows = session.execute(
                select(NotificationLog).where(
                    NotificationLog.alert_id == alert_id,
                    NotificationLog.channel == "telegram",
                )
            ).scalars().all()

        assert len(rows) == 2
        assert {row.user_id for row in rows} == {user_a, user_b_id}

    finally:
        with Session(test_engine) as session:
            session.execute(
                delete(NotificationLog).where(
                    NotificationLog.user_id == user_b_id
                )
            )
            session.execute(
                delete(User).where(User.id == user_b_id)
            )
            session.commit()


def test_stale_worker_cannot_update_notification(
    test_engine, test_records
):
    user_id = test_records["user_id"]
    alert_id = test_records["alert_id"]

    notification_service.create_notification_if_missing(
        user_id, alert_id, "Stale worker test"
    )

    claimed_attempt = notification_service.claim_notification(
        user_id, alert_id
    )
    assert claimed_attempt == 1

    updated, retry_at = notification_service.update_notification_result(
        user_id=user_id,
        alert_id=alert_id,
        attempts=2,
        status="sent",
    )

    assert updated is False
    assert retry_at is None

    with Session(test_engine) as session:
        row = session.execute(
            select(NotificationLog).where(
                NotificationLog.user_id == user_id,
                NotificationLog.alert_id == alert_id,
                NotificationLog.channel == "telegram",
            )
        ).scalar_one()

        assert row.status == "pending"
        assert row.attempts == 1
        assert row.claimed_at is not None
