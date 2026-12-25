from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.connection import engine
from app.database.models import MonitoredLocation, MorningForecastLog
from app.services.weather_service import get_weather
from app.services.weather_formatter import format_forecast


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
                "timezone": item.timezone
            }
            for item in locations
        ]

    summary = {
        "locations_checked": 0,
        "forecasts_due": 0,
        "forecasts_generated": 0,
        "already_generated": 0,
        "not_due": 0,
        "errors": []
    }

    for location in location_data:
        summary["locations_checked"] += 1

        try:
            local_now = datetime.now(
                ZoneInfo(location["timezone"])
            )

            if not force and local_now.hour != 7:
                summary["not_due"] += 1
                continue

            forecast_date = local_now.date()

            with Session(engine) as session:
                existing = session.scalar(
                    select(MorningForecastLog).where(
                        MorningForecastLog.location_id == location["id"],
                        MorningForecastLog.forecast_date == forecast_date
                    )
                )

            if existing:
                summary["already_generated"] += 1
                continue

            summary["forecasts_due"] += 1

            weather = await get_weather(
                location["latitude"],
                location["longitude"],
                location["timezone"]
            )

            message = format_forecast(
                location["name"],
                location["country"],
                weather
            )

            print("\n" + "=" * 55)
            print(f"MORNING FORECAST: {location['name']}, {location['country']}")
            print(f"Local time: {local_now.strftime('%Y-%m-%d %H:%M %Z')}")
            print(message)
            print("=" * 55)

            if not dry_run:
                try:
                    with Session(engine) as session:
                        record = MorningForecastLog(
                            location_id=location["id"],
                            forecast_date=forecast_date
                        )
                        session.add(record)
                        session.commit()

                    summary["forecasts_generated"] += 1

                except IntegrityError:
                    summary["already_generated"] += 1

            else:
                summary["forecasts_generated"] += 1

        except Exception as error:
            summary["errors"].append({
                "location": location["name"],
                "error": str(error)
            })

    return summary
