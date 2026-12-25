from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import engine
from app.database.models import NotificationPreference


def get_or_create_preferences(session: Session, user_id: int):
    preferences = session.scalar(
        select(NotificationPreference).where(
            NotificationPreference.user_id == user_id
        )
    )

    if preferences is None:
        preferences = NotificationPreference(user_id=user_id)
        session.add(preferences)
        session.flush()

    return preferences


def serialize_preferences(preferences: NotificationPreference):
    return {
        "hourly_updates": preferences.hourly_updates,
        "morning_forecast": preferences.morning_forecast,
        "morning_time": preferences.morning_time,
        "rain_alerts": preferences.rain_alerts,
        "temperature_alerts": preferences.temperature_alerts,
        "severe_weather_alerts": preferences.severe_weather_alerts,
        "humidity_alerts": preferences.humidity_alerts,
        "wind_alerts": preferences.wind_alerts,
        "rain_probability_threshold": preferences.rain_probability_threshold,
        "high_temperature_threshold": preferences.high_temperature_threshold,
        "low_temperature_threshold": preferences.low_temperature_threshold,
        "humidity_threshold": preferences.humidity_threshold,
        "wind_speed_threshold": preferences.wind_speed_threshold
    }


def get_preferences(user_id: int):
    with Session(engine) as session:
        preferences = get_or_create_preferences(session, user_id)
        result = serialize_preferences(preferences)
        session.commit()
        return result


def update_preferences(user_id: int, updates: dict):
    with Session(engine) as session:
        preferences = get_or_create_preferences(session, user_id)

        for field, value in updates.items():
            setattr(preferences, field, value)

        session.commit()
        session.refresh(preferences)

        return serialize_preferences(preferences)
