from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.connection import engine
from app.database.models import (
    MonitoredLocation,
    MorningForecastLog,
    NotificationPreference,
    TelegramUser,
    UserLocation,
)
from app.services.weather_service import get_weather
from app.services.weather_formatter import format_forecast
from app.services.telegram_notification_service import (
    queue_morning_forecast_notifications,
)


async def run_morning_forecasts(force: bool = False, dry_run: bool = False):

    with Session(engine) as session:
        locations = session.scalars(
            select(MonitoredLocation).where(
                MonitoredLocation.is_active.is_(True)
            )
        ).all()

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
        "forecasts_due": 0,
        "forecasts_generated": 0,
        "already_generated": 0,
        "not_due": 0,
        "telegram": {
            "eligible_users": 0,
            "queued": 0,
            "skipped": 0,
        },
        "errors": [],
    }

    for location in location_data:
        summary["locations_checked"] += 1

        try:
            local_now = datetime.now(
                ZoneInfo(location["timezone"])
            )
            forecast_date = local_now.date()
            current_time = local_now.strftime("%H:%M")

            with Session(engine) as session:
                due_user_ids = session.scalars(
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
                        UserLocation.location_id == location["id"],
                        UserLocation.is_active.is_(True),
                        TelegramUser.is_active.is_(True),
                        TelegramUser.user_id.is_not(None),
                        NotificationPreference.morning_forecast.is_(True),
                        NotificationPreference.morning_time <= current_time,
                    )
                ).all()

                due_user_ids = set(due_user_ids)

                existing = session.scalar(
                    select(MorningForecastLog).where(
                        MorningForecastLog.location_id == location["id"],
                        MorningForecastLog.forecast_date == forecast_date,
                    )
                )

            legacy_due = force or local_now.hour == 7

            if not force and not due_user_ids and not legacy_due:
                summary["not_due"] += 1
                continue

            if existing and not due_user_ids:
                summary["already_generated"] += 1
                continue

            summary["forecasts_due"] += 1

            weather = await get_weather(
                location["latitude"],
                location["longitude"],
                location["timezone"],
            )

            message = format_forecast(
                location["name"],
                location["country"],
                weather,
            )

            print("\n" + "=" * 55)
            print(
                f"MORNING FORECAST: "
                f"{location['name']}, {location['country']}"
            )
            print(
                f"Local time: "
                f"{local_now.strftime('%Y-%m-%d %H:%M %Z')}"
            )
            print(message)
            print("=" * 55)

            forecast_log_id = existing.id if existing else None

            if not dry_run and forecast_log_id is None:
                try:
                    with Session(engine) as session:
                        record = MorningForecastLog(
                            location_id=location["id"],
                            forecast_date=forecast_date,
                        )
                        session.add(record)
                        session.commit()
                        session.refresh(record)
                        forecast_log_id = record.id

                    summary["forecasts_generated"] += 1

                except IntegrityError:
                    with Session(engine) as session:
                        record = session.scalar(
                            select(MorningForecastLog).where(
                                MorningForecastLog.location_id == location["id"],
                                MorningForecastLog.forecast_date == forecast_date,
                            )
                        )
                        forecast_log_id = record.id if record else None

                    if forecast_log_id is None:
                        raise

                    summary["already_generated"] += 1

            elif existing:
                summary["already_generated"] += 1

            elif dry_run:
                summary["forecasts_generated"] += 1

            if not dry_run and due_user_ids and forecast_log_id is not None:
                queue_summary = queue_morning_forecast_notifications(
                    location_id=location["id"],
                    morning_forecast_log_id=forecast_log_id,
                    message=message,
                    eligible_user_ids=list(due_user_ids),
                )

                summary["telegram"]["eligible_users"] += queue_summary["eligible_users"]
                summary["telegram"]["queued"] += queue_summary["queued"]
                summary["telegram"]["skipped"] += queue_summary["skipped"]

        except Exception as error:
            summary["errors"].append({
                "location": location["name"],
                "error": str(error),
            })

    return summary
