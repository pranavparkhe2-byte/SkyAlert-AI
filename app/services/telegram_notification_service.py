import os
import asyncio
from datetime import datetime, timedelta, timezone

import httpx
from dotenv import load_dotenv
from sqlalchemy import select, update, or_, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.database.connection import engine
from app.database.models import (
    UserLocation,
    NotificationPreference,
    TelegramUser,
    NotificationLog,
)

load_dotenv()

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

if not TOKEN:
    raise RuntimeError("TELEGRAM_BOT_TOKEN missing from .env")

BASE_URL = f"https://api.telegram.org/bot{TOKEN}"

MAX_ATTEMPTS = 4
RETRY_DELAYS = (2, 4, 8)
CLAIM_TIMEOUT_SECONDS = 60


async def send_telegram_notification(chat_id: int, message: str):
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(
            f"{BASE_URL}/sendMessage",
            json={"chat_id": chat_id, "text": message},
        )
        response.raise_for_status()

        data = response.json()

        if not data.get("ok"):
            raise RuntimeError("Telegram message delivery failed.")

        return data


def is_alert_enabled(alert_type: str, preferences: dict):
    category_map = {
        "rain": preferences["rain_alerts"],
        "high_temperature": preferences["temperature_alerts"],
        "low_temperature": preferences["temperature_alerts"],
        "severe_weather": preferences["severe_weather_alerts"],
        "high_humidity": preferences["humidity_alerts"],
        "high_wind": preferences["wind_alerts"],
    }

    return category_map.get(alert_type, False)


def create_notification_if_missing(
    user_id: int,
    alert_id: int,
    message: str,
):
    with Session(engine) as session:
        statement = (
            pg_insert(NotificationLog)
            .values(
                user_id=user_id,
                alert_id=alert_id,
                channel="telegram",
                status="pending",
                message=message,
                attempts=0,
            )
            .on_conflict_do_nothing(
                index_elements=["user_id", "alert_id", "channel"]
            )
        )

        result = session.execute(statement.returning(NotificationLog.id))
        notification_id = result.scalar_one_or_none()
        session.commit()

    return notification_id


def claim_notification(user_id: int, alert_id: int):
    now = datetime.now(timezone.utc)
    stale_before = now - timedelta(seconds=CLAIM_TIMEOUT_SECONDS)

    with Session(engine) as session:
        # Recover a crashed worker's final attempt.
        recovery_statement = (
            update(NotificationLog)
            .where(
                NotificationLog.user_id == user_id,
                NotificationLog.alert_id == alert_id,
                NotificationLog.channel == "telegram",
                NotificationLog.status == "pending",
                NotificationLog.attempts >= MAX_ATTEMPTS,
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

        recovery_result = session.execute(recovery_statement)

        if recovery_result.rowcount:
            session.commit()
            return -1

        statement = (
            update(NotificationLog)
            .where(
                NotificationLog.user_id == user_id,
                NotificationLog.alert_id == alert_id,
                NotificationLog.channel == "telegram",
                NotificationLog.status.in_(["pending", "failed"]),
                NotificationLog.attempts < MAX_ATTEMPTS,
                or_(
                    NotificationLog.claimed_at.is_(None),
                    NotificationLog.claimed_at <= stale_before,
                ),
                or_(
                    NotificationLog.next_retry_at.is_(None),
                    NotificationLog.next_retry_at <= now,
                ),
            )
            .values(
                status="pending",
                attempts=NotificationLog.attempts + 1,
                claimed_at=now,
                next_retry_at=None,
                error_message=None,
            )
            .returning(NotificationLog.attempts)
        )

        result = session.execute(statement).scalar_one_or_none()
        session.commit()

        return result

def update_notification_result(
    user_id: int,
    alert_id: int,
    attempts: int,
    status: str,
    error_message: str | None = None,
):
    now = datetime.now(timezone.utc)

    next_retry_at = None

    if status == "failed" and attempts < MAX_ATTEMPTS:
        delay = RETRY_DELAYS[attempts - 1]
        next_retry_at = now + timedelta(seconds=delay)

    with Session(engine) as session:
        result = session.execute(
            update(NotificationLog)
            .where(
                NotificationLog.user_id == user_id,
                NotificationLog.alert_id == alert_id,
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

    return updated, next_retry_at if updated else None


async def deliver_to_one_subscriber(
    user_id: int,
    chat_id: int,
    alert_id: int,
    message: str,
):
    create_notification_if_missing(
        user_id=user_id,
        alert_id=alert_id,
        message=message,
    )

    for attempt in range(1, MAX_ATTEMPTS + 1):
        claimed_attempt = claim_notification(user_id, alert_id)

        if claimed_attempt is None:
            return "skipped"

        if claimed_attempt == -1:
            return "failed"

        try:
            await send_telegram_notification(chat_id, message)

            updated, _ = update_notification_result(
                user_id=user_id,
                alert_id=alert_id,
                attempts=claimed_attempt,
                status="sent",
            )

            return "sent" if updated else "skipped"

        except Exception as error:
            updated, retry_at = update_notification_result(
                user_id=user_id,
                alert_id=alert_id,
                attempts=claimed_attempt,
                status="failed",
                error_message=str(error),
            )

            if not updated:
                return "skipped"

            if claimed_attempt >= MAX_ATTEMPTS:
                return "failed"

            if retry_at is None:
                return "failed"

            delay = RETRY_DELAYS[claimed_attempt - 1]
            await asyncio.sleep(delay)

    return "failed"


def queue_alert_notifications(
    location_id: int,
    alert_id: int,
    alert_type: str,
    message: str,
    eligible_user_ids: set[int],
):
    """
    Persist eligible alert notifications without sending Telegram messages.
    """
    summary = {
        "eligible_users": 0,
        "queued": 0,
        "skipped": 0,
    }

    if not eligible_user_ids:
        return summary

    with Session(engine) as session:
        recipients = session.execute(
            select(
                TelegramUser.user_id,
                NotificationPreference,
            )
            .join(
                UserLocation,
                UserLocation.user_id == TelegramUser.user_id,
            )
            .join(
                NotificationPreference,
                NotificationPreference.user_id == TelegramUser.user_id,
            )
            .where(
                UserLocation.location_id == location_id,
                UserLocation.is_active.is_(True),
                TelegramUser.is_active.is_(True),
                TelegramUser.user_id.in_(eligible_user_ids),
            )
        ).all()

        eligible_recipients = []

        for user_id, preferences in recipients:
            preference_data = {
                "rain_alerts": preferences.rain_alerts,
                "temperature_alerts": preferences.temperature_alerts,
                "severe_weather_alerts": preferences.severe_weather_alerts,
                "humidity_alerts": preferences.humidity_alerts,
                "wind_alerts": preferences.wind_alerts,
            }

            if is_alert_enabled(alert_type, preference_data):
                eligible_recipients.append(user_id)

        summary["eligible_users"] = len(eligible_recipients)

        for user_id in eligible_recipients:
            statement = (
                pg_insert(NotificationLog)
                .values(
                    user_id=user_id,
                    alert_id=alert_id,
                    channel="telegram",
                    status="pending",
                    message=message,
                    attempts=0,
                )
                .on_conflict_do_nothing(
                    index_elements=["user_id", "alert_id", "channel"]
                )
                .returning(NotificationLog.id)
            )

            notification_id = session.execute(statement).scalar_one_or_none()

            if notification_id is not None:
                summary["queued"] += 1
            else:
                summary["skipped"] += 1

        session.commit()

    return summary


async def deliver_alert_to_subscribers(
    location_id: int,
    alert_id: int,
    alert_type: str,
    message: str,
    eligible_user_ids: set[int],
):
    summary = {
        "eligible_users": 0,
        "sent": 0,
        "failed": 0,
        "skipped": 0,
    }

    if not eligible_user_ids:
        return summary

    with Session(engine) as session:
        recipients = session.execute(
            select(
                TelegramUser.user_id,
                TelegramUser.chat_id,
                NotificationPreference,
            )
            .join(
                UserLocation,
                UserLocation.user_id == TelegramUser.user_id,
            )
            .join(
                NotificationPreference,
                NotificationPreference.user_id == TelegramUser.user_id,
            )
            .where(
                UserLocation.location_id == location_id,
                UserLocation.is_active.is_(True),
                TelegramUser.is_active.is_(True),
                TelegramUser.user_id.in_(eligible_user_ids),
            )
        ).all()

        recipient_data = []

        for user_id, chat_id, preferences in recipients:
            preference_data = {
                "rain_alerts": preferences.rain_alerts,
                "temperature_alerts": preferences.temperature_alerts,
                "severe_weather_alerts": preferences.severe_weather_alerts,
                "humidity_alerts": preferences.humidity_alerts,
                "wind_alerts": preferences.wind_alerts,
            }

            if is_alert_enabled(alert_type, preference_data):
                recipient_data.append((user_id, chat_id))

    summary["eligible_users"] = len(recipient_data)

    for user_id, chat_id in recipient_data:
        try:
            result = await deliver_to_one_subscriber(
                user_id=user_id,
                chat_id=chat_id,
                alert_id=alert_id,
                message=message,
            )

            summary[result] += 1

        except Exception as error:
            print(
                f"[SkyAlert AI] Notification processing error "
                f"for user {user_id}, alert {alert_id}: {error}"
            )
            summary["failed"] += 1

    return summary





# --------------------------------------------------
# MORNING FORECAST TELEGRAM DELIVERY
# --------------------------------------------------

def create_morning_notification_if_missing(
    user_id: int,
    morning_forecast_log_id: int,
    message: str,
):
    with Session(engine) as session:
        statement = (
            pg_insert(NotificationLog)
            .values(
                user_id=user_id,
                alert_id=None,
                morning_forecast_log_id=morning_forecast_log_id,
                channel="telegram",
                status="pending",
                message=message,
                attempts=0,
            )
            .on_conflict_do_nothing(
                index_elements=[
                    "user_id",
                    "morning_forecast_log_id",
                    "channel",
                ],
                index_where=text(
                    "morning_forecast_log_id IS NOT NULL"
                ),
            )
        )

        result = session.execute(statement.returning(NotificationLog.id))
        notification_id = result.scalar_one_or_none()
        session.commit()

    return notification_id


def claim_morning_notification(
    user_id: int,
    morning_forecast_log_id: int,
):
    now = datetime.now(timezone.utc)
    stale_before = now - timedelta(
        seconds=CLAIM_TIMEOUT_SECONDS
    )

    with Session(engine) as session:
        recovery = session.execute(
            update(NotificationLog)
            .where(
                NotificationLog.user_id == user_id,
                NotificationLog.morning_forecast_log_id
                == morning_forecast_log_id,
                NotificationLog.channel == "telegram",
                NotificationLog.status == "pending",
                NotificationLog.attempts >= MAX_ATTEMPTS,
                NotificationLog.claimed_at <= stale_before,
            )
            .values(
                status="failed",
                error_message="Morning forecast delivery timed out.",
                claimed_at=None,
                next_retry_at=None,
            )
        )

        if recovery.rowcount:
            session.commit()
            return -1

        statement = (
            update(NotificationLog)
            .where(
                NotificationLog.user_id == user_id,
                NotificationLog.morning_forecast_log_id
                == morning_forecast_log_id,
                NotificationLog.channel == "telegram",
                NotificationLog.status.in_(["pending", "failed"]),
                NotificationLog.attempts < MAX_ATTEMPTS,
                or_(
                    NotificationLog.claimed_at.is_(None),
                    NotificationLog.claimed_at <= stale_before,
                ),
                or_(
                    NotificationLog.next_retry_at.is_(None),
                    NotificationLog.next_retry_at <= now,
                ),
            )
            .values(
                status="pending",
                attempts=NotificationLog.attempts + 1,
                claimed_at=now,
                next_retry_at=None,
                error_message=None,
            )
            .returning(NotificationLog.attempts)
        )

        result = session.execute(statement).scalar_one_or_none()
        session.commit()

        return result


def update_morning_notification_result(
    user_id: int,
    morning_forecast_log_id: int,
    attempts: int,
    status: str,
    error_message: str | None = None,
):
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
                NotificationLog.user_id == user_id,
                NotificationLog.morning_forecast_log_id
                == morning_forecast_log_id,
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

    return updated, next_retry_at if updated else None


async def deliver_morning_forecast_to_one_subscriber(
    user_id: int,
    chat_id: int,
    morning_forecast_log_id: int,
    message: str,
):
    create_morning_notification_if_missing(
        user_id=user_id,
        morning_forecast_log_id=morning_forecast_log_id,
        message=message,
    )

    # Always reuse the originally persisted forecast message on retries.
    with Session(engine) as session:
        stored_message = session.scalar(
            select(NotificationLog.message).where(
                NotificationLog.user_id == user_id,
                NotificationLog.morning_forecast_log_id
                == morning_forecast_log_id,
                NotificationLog.channel == "telegram",
            )
        )

    if stored_message is not None:
        message = stored_message

    for attempt in range(1, MAX_ATTEMPTS + 1):
        claimed_attempt = claim_morning_notification(
            user_id,
            morning_forecast_log_id,
        )

        if claimed_attempt is None:
            return "skipped"

        if claimed_attempt == -1:
            return "failed"

        try:
            await send_telegram_notification(chat_id, message)

            updated, _ = update_morning_notification_result(
                user_id=user_id,
                morning_forecast_log_id=morning_forecast_log_id,
                attempts=claimed_attempt,
                status="sent",
            )

            return "sent" if updated else "skipped"

        except Exception as error:
            updated, retry_at = update_morning_notification_result(
                user_id=user_id,
                morning_forecast_log_id=morning_forecast_log_id,
                attempts=claimed_attempt,
                status="failed",
                error_message=str(error),
            )

            if not updated or claimed_attempt >= MAX_ATTEMPTS:
                return "failed"

            if retry_at is None:
                return "failed"

            await asyncio.sleep(RETRY_DELAYS[claimed_attempt - 1])

    return "failed"


def queue_morning_forecast_notifications(
    location_id: int,
    morning_forecast_log_id: int,
    message: str,
    eligible_user_ids: set[int],
):
    """
    Persist eligible morning forecasts without sending Telegram messages.
    """
    summary = {
        "eligible_users": 0,
        "queued": 0,
        "skipped": 0,
    }

    if not eligible_user_ids:
        return summary

    with Session(engine) as session:
        recipients = session.execute(
            select(TelegramUser.user_id)
            .join(
                UserLocation,
                UserLocation.user_id == TelegramUser.user_id,
            )
            .join(
                NotificationPreference,
                NotificationPreference.user_id == TelegramUser.user_id,
            )
            .where(
                UserLocation.location_id == location_id,
                UserLocation.is_active.is_(True),
                TelegramUser.is_active.is_(True),
                TelegramUser.user_id.in_(eligible_user_ids),
                NotificationPreference.morning_forecast.is_(True),
            )
        ).scalars().all()

        summary["eligible_users"] = len(recipients)

        for user_id in recipients:
            statement = (
                pg_insert(NotificationLog)
                .values(
                    user_id=user_id,
                    alert_id=None,
                    morning_forecast_log_id=morning_forecast_log_id,
                    channel="telegram",
                    status="pending",
                    message=message,
                    attempts=0,
                )
                .on_conflict_do_nothing(
                    index_elements=[
                        "user_id",
                        "morning_forecast_log_id",
                        "channel",
                    ],
                    index_where=text(
                        "morning_forecast_log_id IS NOT NULL"
                    ),
                )
                .returning(NotificationLog.id)
            )

            notification_id = session.execute(statement).scalar_one_or_none()

            if notification_id is not None:
                summary["queued"] += 1
            else:
                summary["skipped"] += 1

        session.commit()

    return summary


async def deliver_morning_forecast_to_subscribers(
    location_id: int,
    morning_forecast_log_id: int,
    message: str,
    eligible_user_ids: set[int],
):
    summary = {
        "eligible_users": 0,
        "sent": 0,
        "failed": 0,
        "skipped": 0,
    }

    if not eligible_user_ids:
        return summary

    with Session(engine) as session:
        recipients = session.execute(
            select(
                TelegramUser.user_id,
                TelegramUser.chat_id,
            )
            .join(
                UserLocation,
                UserLocation.user_id == TelegramUser.user_id,
            )
            .join(
                NotificationPreference,
                NotificationPreference.user_id == TelegramUser.user_id,
            )
            .where(
                UserLocation.location_id == location_id,
                UserLocation.is_active.is_(True),
                TelegramUser.is_active.is_(True),
                TelegramUser.user_id.in_(eligible_user_ids),
                NotificationPreference.morning_forecast.is_(True),
            )
        ).all()

        recipient_data = list(recipients)

    summary["eligible_users"] = len(recipient_data)

    for user_id, chat_id in recipient_data:
        try:
            result = await deliver_morning_forecast_to_one_subscriber(
                user_id=user_id,
                chat_id=chat_id,
                morning_forecast_log_id=morning_forecast_log_id,
                message=message,
            )

            summary[result] += 1

        except Exception as error:
            print(
                "[SkyAlert AI] Morning forecast delivery error "
                f"for user {user_id}: {error}"
            )
            summary["failed"] += 1

    return summary

