from datetime import datetime, timedelta, timezone

from sqlalchemy import select, distinct
from sqlalchemy.orm import Session

from app.database.connection import engine
from app.database.models import (
    MonitoredLocation,
    UserLocation,
    NotificationPreference,
    TelegramUser,
    WeatherAlert,
)
from app.services.weather_service import get_weather
from app.alerts.alert_engine import evaluate_personalized_weather_alerts
from app.services.notification_preference_service import serialize_preferences
from app.services.telegram_notification_service import deliver_alert_to_subscribers


async def run_weather_monitoring(dry_run: bool = True):

    with Session(engine) as session:
        locations = session.execute(
            select(MonitoredLocation)
            .join(
                UserLocation,
                UserLocation.location_id == MonitoredLocation.id,
            )
            .where(UserLocation.is_active.is_(True))
            .distinct()
        ).scalars().all()

        location_data = [
            {
                "id": item.id,
                "name": item.name,
                "country": item.country,
                "latitude": item.latitude,
                "longitude": item.longitude,
                "timezone": item.timezone,
            }
            for item in locations
        ]

    summary = {
        "locations_checked": 0,
        "alerts_detected": 0,
        "alerts_saved": 0,
        "notifications_sent": 0,
        "notifications_failed": 0,
        "notifications_skipped": 0,
        "dry_run": dry_run,
        "errors": [],
    }

    for location in location_data:
        try:
            weather = await get_weather(
                location["latitude"],
                location["longitude"],
                location["timezone"],
            )

            with Session(engine) as session:
                subscribers = session.execute(
                    select(
                        UserLocation.user_id,
                        NotificationPreference,
                        TelegramUser.is_active,
                    )
                    .join(
                        NotificationPreference,
                        NotificationPreference.user_id == UserLocation.user_id,
                    )
                    .outerjoin(
                        TelegramUser,
                        TelegramUser.user_id == UserLocation.user_id,
                    )
                    .where(
                        UserLocation.location_id == location["id"],
                        UserLocation.is_active.is_(True),
                    )
                ).all()

                subscriber_data = [
                    {
                        "user_id": user_id,
                        "preferences": serialize_preferences(preferences),
                        "telegram_linked": telegram_active is True,
                    }
                    for user_id, preferences, telegram_active in subscribers
                ]

            summary["locations_checked"] += 1

            eligible_alerts = {}

            for subscriber in subscriber_data:
                result = evaluate_personalized_weather_alerts(
                    weather,
                    location["name"],
                    location["country"],
                    subscriber["preferences"],
                )

                summary["alerts_detected"] += result["alert_count"]

                for alert in result["alerts"]:
                    alert_type = alert["type"]

                    if alert_type not in eligible_alerts:
                        eligible_alerts[alert_type] = {
                            "alert": alert,
                            "user_ids": set(),
                        }

                    if subscriber["telegram_linked"]:
                        eligible_alerts[alert_type]["user_ids"].add(
                            subscriber["user_id"]
                        )

            for alert_type, alert_data in eligible_alerts.items():
                alert = alert_data["alert"]
                eligible_user_ids = alert_data["user_ids"]

                cutoff = datetime.now(timezone.utc) - timedelta(hours=3)

                with Session(engine) as session:
                    existing = session.scalar(
                        select(WeatherAlert).where(
                            WeatherAlert.location_id == location["id"],
                            WeatherAlert.alert_type == alert_type,
                            WeatherAlert.observed_at >= cutoff,
                        )
                    )

                    if existing:
                        alert_id = existing.id
                    else:
                        record = WeatherAlert(
                            location_id=location["id"],
                            alert_type=alert_type,
                            severity=alert["severity"],
                            message=alert["message"],
                        )

                        session.add(record)
                        session.commit()
                        session.refresh(record)

                        alert_id = record.id
                        summary["alerts_saved"] += 1

                if dry_run or not eligible_user_ids:
                    continue

                delivery = await deliver_alert_to_subscribers(
                    location_id=location["id"],
                    alert_id=alert_id,
                    alert_type=alert_type,
                    message=alert["message"],
                    eligible_user_ids=eligible_user_ids,
                )

                summary["notifications_sent"] += delivery["sent"]
                summary["notifications_failed"] += delivery["failed"]
                summary["notifications_skipped"] += delivery["skipped"]

        except Exception as error:
            summary["errors"].append({
                "location": location["name"],
                "error": str(error),
            })

    return summary


