from pathlib import Path
import os
from uuid import uuid4

import pytest
from dotenv import load_dotenv
from sqlalchemy import URL, create_engine, select
from sqlalchemy.orm import Session

from app.database.models import (
    Base,
    User,
    TelegramUser,
    MonitoredLocation,
    WeatherAlert,
    NotificationLog,
)
from app.workers import notification_retry_worker as worker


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
    monkeypatch.setattr(worker, "engine", test_db)

    yield test_db

    test_db.dispose()


@pytest.fixture
def notification_record(test_engine):
    unique = uuid4().hex[:12]

    with Session(test_engine) as session:
        user = User(email=f"worker_{unique}@example.com")
        location = MonitoredLocation(
            name=f"Worker City {unique}",
            country="India",
            state="Maharashtra",
            latitude=18.5204,
            longitude=73.8567,
            timezone="Asia/Kolkata",
        )

        session.add_all([user, location])
        session.flush()

        telegram_user = TelegramUser(
            telegram_id=900000000 + int(unique[:8], 16),
            chat_id=800000000 + int(unique[:8], 16),
            user_id=user.id,
        )

        alert = WeatherAlert(
            location_id=location.id,
            alert_type="rain",
            severity="moderate",
            message="Worker test alert",
        )

        session.add_all([telegram_user, alert])
        session.flush()

        notification = NotificationLog(
            user_id=user.id,
            alert_id=alert.id,
            channel="telegram",
            status="pending",
            message="Worker test notification",
            attempts=0,
        )

        session.add(notification)
        session.commit()

        result = {
            "user_id": user.id,
            "notification_id": notification.id,
        }

    yield result

    with Session(test_engine) as session:
        session.query(NotificationLog).filter_by(
            user_id=result["user_id"]
        ).delete(synchronize_session=False)

        session.query(TelegramUser).filter_by(
            user_id=result["user_id"]
        ).delete(synchronize_session=False)

        session.query(User).filter_by(
            id=result["user_id"]
        ).delete(synchronize_session=False)

        session.commit()


def test_worker_claims_due_notification(
    test_engine,
    notification_record,
):
    claimed = worker.claim_due_notifications()

    assert len(claimed) == 1

    notification = claimed[0]

    assert notification.notification_id == notification_record["notification_id"]
    assert notification.user_id == notification_record["user_id"]
    assert notification.attempts == 1
    assert notification.message == "Worker test notification"
    assert notification.chat_id > 0

    with Session(test_engine) as session:
        stored = session.get(
            NotificationLog,
            notification.notification_id,
        )

        assert stored.status == "pending"
        assert stored.attempts == 1
        assert stored.claimed_at is not None


def test_second_worker_cannot_claim_same_notification(
    notification_record,
):
    first_batch = worker.claim_due_notifications()
    second_batch = worker.claim_due_notifications()

    assert len(first_batch) == 1
    assert second_batch == []


def test_failed_notification_is_scheduled_for_retry(
    test_engine,
    notification_record,
):
    claimed = worker.claim_due_notifications()
    notification = claimed[0]

    updated = worker.update_claimed_notification(
        notification_id=notification.notification_id,
        attempts=notification.attempts,
        status="failed",
        error_message="Temporary Telegram failure",
    )

    assert updated is True

    with Session(test_engine) as session:
        stored = session.get(
            NotificationLog,
            notification.notification_id,
        )

        assert stored.status == "failed"
        assert stored.claimed_at is None
        assert stored.next_retry_at is not None
        assert stored.error_message == "Temporary Telegram failure"


def test_notification_waits_until_retry_time(
    test_engine,
    notification_record,
):
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import update

    first_batch = worker.claim_due_notifications()

    assert len(first_batch) == 1

    notification = first_batch[0]

    worker.update_claimed_notification(
        notification_id=notification.notification_id,
        attempts=notification.attempts,
        status="failed",
        error_message="Temporary failure",
    )

    second_batch = worker.claim_due_notifications()

    assert second_batch == []

    with Session(test_engine) as session:
        session.execute(
            update(NotificationLog)
            .where(
                NotificationLog.id == notification.notification_id
            )
            .values(
                next_retry_at=(
                    datetime.now(timezone.utc)
                    - timedelta(seconds=1)
                )
            )
        )
        session.commit()

    retry_batch = worker.claim_due_notifications()

    assert len(retry_batch) == 1
    assert retry_batch[0].attempts == 2


def test_stale_attempt_cannot_overwrite_newer_result(
    test_engine,
    notification_record,
):
    first_batch = worker.claim_due_notifications()
    first_attempt = first_batch[0]

    updated = worker.update_claimed_notification(
        notification_id=first_attempt.notification_id,
        attempts=first_attempt.attempts,
        status="failed",
        error_message="First attempt failed",
    )

    assert updated is True

    with Session(test_engine) as session:
        session.execute(
            update(NotificationLog)
            .where(
                NotificationLog.id == first_attempt.notification_id
            )
            .values(
                next_retry_at=(
                    datetime.now(timezone.utc)
                    - timedelta(seconds=1)
                )
            )
        )
        session.commit()

    second_batch = worker.claim_due_notifications()

    assert len(second_batch) == 1
    assert second_batch[0].attempts == 2

    stale_update = worker.update_claimed_notification(
        notification_id=first_attempt.notification_id,
        attempts=first_attempt.attempts,
        status="sent",
    )

    assert stale_update is False

    with Session(test_engine) as session:
        stored = session.get(
            NotificationLog,
            first_attempt.notification_id,
        )

        assert stored.status == "pending"
        assert stored.attempts == 2

from datetime import datetime, timedelta, timezone
from sqlalchemy import update

import asyncio
from unittest.mock import AsyncMock


def test_worker_sends_notification_successfully(
    test_engine,
    notification_record,
    monkeypatch,
):
    notification = worker.claim_due_notifications()[0]

    send_mock = AsyncMock()
    monkeypatch.setattr(
        "app.services.telegram_notification_service.send_telegram_notification",
        send_mock,
    )

    result = asyncio.run(
        worker.process_claimed_notification(notification)
    )

    assert result == "sent"
    send_mock.assert_awaited_once_with(
        notification.chat_id,
        notification.message,
    )

    with Session(test_engine) as session:
        stored = session.get(
            NotificationLog,
            notification.notification_id,
        )
        assert stored.status == "sent"
        assert stored.delivered_at is not None
        assert stored.claimed_at is None


def test_worker_schedules_retry_after_telegram_failure(
    test_engine,
    notification_record,
    monkeypatch,
):
    notification = worker.claim_due_notifications()[0]

    send_mock = AsyncMock(
        side_effect=RuntimeError("Simulated Telegram failure")
    )
    monkeypatch.setattr(
        "app.services.telegram_notification_service.send_telegram_notification",
        send_mock,
    )

    result = asyncio.run(
        worker.process_claimed_notification(notification)
    )

    assert result == "failed"
    send_mock.assert_awaited_once()

    with Session(test_engine) as session:
        stored = session.get(
            NotificationLog,
            notification.notification_id,
        )
        assert stored.status == "failed"
        assert stored.next_retry_at is not None
        assert stored.claimed_at is None
from datetime import datetime, timedelta, timezone
from sqlalchemy import update

def test_final_attempt_timeout_marks_notification_failed(
    test_engine,
    notification_record,
):
    stale_time = datetime.now(timezone.utc) - timedelta(seconds=120)

    with Session(test_engine) as session:
        session.execute(
            update(NotificationLog)
            .where(
                NotificationLog.id == notification_record["notification_id"]
            )
            .values(
                status="pending",
                attempts=worker.MAX_ATTEMPTS,
                claimed_at=stale_time,
                next_retry_at=None,
            )
        )
        session.commit()

    claimed = worker.claim_due_notifications()

    assert claimed == []

    with Session(test_engine) as session:
        stored = session.get(
            NotificationLog,
            notification_record["notification_id"],
        )

        assert stored.status == "failed"
        assert stored.attempts == worker.MAX_ATTEMPTS
        assert stored.claimed_at is None
        assert stored.next_retry_at is None
        assert "maximum attempts exhausted" in stored.error_message.lower()
from threading import Barrier
from concurrent.futures import ThreadPoolExecutor


def test_concurrent_workers_claim_notification_only_once(
    notification_record,
):
    barrier = Barrier(2)

    def claim():
        barrier.wait()
        return worker.claim_due_notifications()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: claim(), range(2)))

    claimed = [item for batch in results for item in batch]

    assert len(claimed) == 1
    assert claimed[0].notification_id == notification_record["notification_id"]

    with Session(worker.engine) as session:
        stored = session.get(
            NotificationLog,
            notification_record["notification_id"],
        )

        assert stored.attempts == 1
        assert stored.status == "pending"
def test_inactive_telegram_account_notification_is_not_claimed(
    test_engine,
    notification_record,
):
    with Session(test_engine) as session:
        telegram_user = session.query(TelegramUser).filter_by(
            user_id=notification_record["user_id"]
        ).one()

        telegram_user.is_active = False
        session.commit()

    claimed = worker.claim_due_notifications()

    assert claimed == []

    with Session(test_engine) as session:
        stored = session.get(
            NotificationLog,
            notification_record["notification_id"],
        )

        assert stored.status == "pending"
        assert stored.attempts == 0

def test_shutdown_releases_claim_without_consuming_attempt(
    test_engine,
    notification_record,
):
    import asyncio

    stop_event = asyncio.Event()
    stop_event.set()

    async def unexpected_delivery(item):
        raise AssertionError("Delivery must not start after shutdown.")

    from unittest.mock import patch

    with patch.object(
        worker,
        "process_claimed_notification",
        unexpected_delivery,
    ):
        summary = asyncio.run(
            worker.process_notification_batch(stop_event=stop_event)
        )

    assert summary["claimed"] == 1
    assert summary["sent"] == 0

    with Session(test_engine) as session:
        stored = session.get(
            NotificationLog,
            notification_record["notification_id"],
        )

        assert stored.status == "pending"
        assert stored.attempts == 0
        assert stored.claimed_at is None
