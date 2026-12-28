from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.database.connection import engine
from app.database.models import NotificationLog, TelegramUser


MAX_ATTEMPTS = 4
CLAIM_TIMEOUT_SECONDS = 120
BATCH_SIZE = 5
POLL_INTERVAL_SECONDS = 2
RETRY_DELAYS = (2, 4, 8)


@dataclass(frozen=True)
class ClaimedNotification:
    notification_id: int
    user_id: int
    chat_id: int
    message: str
    attempts: int
    alert_id: int | None
    morning_forecast_log_id: int | None


def claim_due_notifications(
    batch_size: int = BATCH_SIZE,
) -> list[ClaimedNotification]:
    """
    Atomically claim due Telegram notifications.

    PostgreSQL SKIP LOCKED allows multiple worker processes
    to claim separate notifications without blocking each other.
    """
    now = datetime.now(timezone.utc)
    stale_before = now - timedelta(seconds=CLAIM_TIMEOUT_SECONDS)

    claimed: list[ClaimedNotification] = []

    with Session(engine) as session:
        # Recover notifications whose final attempt was abandoned.
        session.execute(
            update(NotificationLog)
            .where(
                NotificationLog.channel == "telegram",
                NotificationLog.status == "pending",
                NotificationLog.attempts >= MAX_ATTEMPTS,
                NotificationLog.claimed_at.is_not(None),
                NotificationLog.claimed_at <= stale_before,
            )
            .values(
                status="failed",
                error_message=(
                    "Delivery attempt timed out; maximum attempts exhausted."
                ),
                claimed_at=None,
                next_retry_at=None,
            )
        )

        statement = (
            select(NotificationLog, TelegramUser.chat_id)
            .join(
                TelegramUser,
                TelegramUser.user_id == NotificationLog.user_id,
            )
            .where(
                NotificationLog.channel == "telegram",
                NotificationLog.status.in_(["pending", "failed"]),
                NotificationLog.attempts < MAX_ATTEMPTS,
                TelegramUser.is_active.is_(True),
                or_(
                    NotificationLog.claimed_at.is_(None),
                    NotificationLog.claimed_at <= stale_before,
                ),
                or_(
                    NotificationLog.next_retry_at.is_(None),
                    NotificationLog.next_retry_at <= now,
                ),
            )
            .order_by(
                NotificationLog.created_at.asc(),
                NotificationLog.id.asc(),
            )
            .limit(batch_size)
            .with_for_update(
                skip_locked=True,
                of=NotificationLog,
            )
        )

        rows = session.execute(statement).all()

        for notification, chat_id in rows:
            notification.status = "pending"
            notification.attempts += 1
            notification.claimed_at = now
            notification.next_retry_at = None
            notification.error_message = None

            claimed.append(
                ClaimedNotification(
                    notification_id=notification.id,
                    user_id=notification.user_id,
                    chat_id=chat_id,
                    message=notification.message,
                    attempts=notification.attempts,
                    alert_id=notification.alert_id,
                    morning_forecast_log_id=(
                        notification.morning_forecast_log_id
                    ),
                )
            )

        session.commit()

    return claimed


def update_claimed_notification(
    notification_id: int,
    attempts: int,
    status: str,
    error_message: str | None = None,
) -> bool:
    """
    Update a claimed notification using attempt-number fencing.

    Failed attempts are scheduled for a later worker poll.
    No inline sleep is performed.
    """
    if status not in {"sent", "failed"}:
        raise ValueError("Unsupported notification status.")

    now = datetime.now(timezone.utc)
    next_retry_at = None

    if status == "failed" and attempts < MAX_ATTEMPTS:
        next_retry_at = now + timedelta(
            seconds=RETRY_DELAYS[attempts - 1]
        )

    with Session(engine) as session:
        result = session.execute(
            update(NotificationLog)
            .where(
                NotificationLog.id == notification_id,
                NotificationLog.channel == "telegram",
                NotificationLog.status == "pending",
                NotificationLog.claimed_at.is_not(None),
                NotificationLog.attempts == attempts,
            )
            .values(
                status=status,
                error_message=error_message,
                delivered_at=now if status == "sent" else None,
                claimed_at=None,
                next_retry_at=next_retry_at,
            )
        )

        updated = result.rowcount == 1
        session.commit()

    return updated

async def process_claimed_notification(
    notification: ClaimedNotification,
) -> str:
    """
    Deliver one already-claimed notification through Telegram.
    """
    from app.services.telegram_notification_service import (
        send_telegram_notification,
    )

    try:
        await send_telegram_notification(
            notification.chat_id,
            notification.message,
        )

    except Exception as error:
        updated = update_claimed_notification(
            notification_id=notification.notification_id,
            attempts=notification.attempts,
            status="failed",
            error_message=str(error),
        )

        return "failed" if updated else "skipped"

    updated = update_claimed_notification(
        notification_id=notification.notification_id,
        attempts=notification.attempts,
        status="sent",
    )

    return "sent" if updated else "skipped"


def release_claimed_notifications(
    notifications: list[ClaimedNotification],
) -> int:
    """
    Release unprocessed claims without consuming retry attempts.
    """
    released = 0

    with Session(engine) as session:
        for notification in notifications:
            result = session.execute(
                update(NotificationLog)
                .where(
                    NotificationLog.id == notification.notification_id,
                    NotificationLog.channel == "telegram",
                    NotificationLog.status == "pending",
                    NotificationLog.claimed_at.is_not(None),
                    NotificationLog.attempts == notification.attempts,
                )
                .values(
                    attempts=NotificationLog.attempts - 1,
                    claimed_at=None,
                    next_retry_at=None,
                    error_message=None,
                )
            )

            released += result.rowcount

        session.commit()

    return released


async def process_notification_batch(
    batch_size: int = BATCH_SIZE,
    stop_event=None,
) -> dict[str, int]:
    """
    Process a batch and release unprocessed claims during shutdown.
    """
    notifications = claim_due_notifications(batch_size)

    summary = {
        "claimed": len(notifications),
        "sent": 0,
        "failed": 0,
        "skipped": 0,
    }

    for index, notification in enumerate(notifications):
        if stop_event is not None and stop_event.is_set():
            release_claimed_notifications(notifications[index:])
            break

        result = await process_claimed_notification(notification)
        summary[result] += 1

    return summary

async def run_worker(stop_event=None):
    """
    Continuously poll PostgreSQL and process due notifications.

    The optional stop_event supports graceful shutdown and testing.
    """
    import asyncio

    print("[SkyAlert AI] Notification retry worker started.")

    try:
        while stop_event is None or not stop_event.is_set():
            try:
                summary = await process_notification_batch(stop_event=stop_event)

                if summary["claimed"]:
                    print(
                        "[SkyAlert AI] Notification batch:",
                        summary,
                    )

            except asyncio.CancelledError:
                raise

            except Exception as error:
                print(
                    "[SkyAlert AI] Notification worker error:",
                    error,
                )

            if stop_event is None:
                await asyncio.sleep(POLL_INTERVAL_SECONDS)
            else:
                try:
                    await asyncio.wait_for(
                        stop_event.wait(),
                        timeout=POLL_INTERVAL_SECONDS,
                    )
                except asyncio.TimeoutError:
                    pass

    except asyncio.CancelledError:
        print("[SkyAlert AI] Notification worker shutdown requested.")
        raise

    finally:
        print("[SkyAlert AI] Notification retry worker stopped.")
