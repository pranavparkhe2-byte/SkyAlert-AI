import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator

from app.auth.dependencies import get_current_user
from app.database.models import User
from app.services.notification_preference_service import (
    get_preferences,
    update_preferences
)

router = APIRouter(prefix="/preferences", tags=["Notification Preferences"])


class PreferenceUpdate(BaseModel):
    hourly_updates: bool | None = None
    morning_forecast: bool | None = None
    morning_time: str | None = None

    rain_alerts: bool | None = None
    temperature_alerts: bool | None = None
    severe_weather_alerts: bool | None = None
    humidity_alerts: bool | None = None
    wind_alerts: bool | None = None

    rain_probability_threshold: int | None = Field(default=None, ge=0, le=100)
    high_temperature_threshold: float | None = None
    low_temperature_threshold: float | None = None
    humidity_threshold: int | None = Field(default=None, ge=0, le=100)
    wind_speed_threshold: float | None = Field(default=None, ge=0)

    @field_validator("morning_time")
    @classmethod
    def validate_morning_time(cls, value):
        if value is not None and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
            raise ValueError("morning_time must be in HH:MM format.")
        return value

    @field_validator("high_temperature_threshold", "low_temperature_threshold")
    @classmethod
    def validate_temperature(cls, value):
        if value is not None and not -100 <= value <= 100:
            raise ValueError("Temperature threshold must be between -100 and 100.")
        return value

    @model_validator(mode="after")
    def validate_temperature_order(self):
        high = self.high_temperature_threshold
        low = self.low_temperature_threshold

        if high is not None and low is not None and high <= low:
            raise ValueError("High temperature must be greater than low temperature.")

        return self


@router.get("")
def read_preferences(current_user: User = Depends(get_current_user)):
    return {
        "status": "success",
        "preferences": get_preferences(current_user.id)
    }


@router.patch("")
def patch_preferences(
    request: PreferenceUpdate,
    current_user: User = Depends(get_current_user)
):
    updates = request.model_dump(exclude_unset=True)

    if not updates:
        raise HTTPException(status_code=400, detail="No preference fields provided.")

    current = get_preferences(current_user.id)
    high = updates.get("high_temperature_threshold", current["high_temperature_threshold"])
    low = updates.get("low_temperature_threshold", current["low_temperature_threshold"])

    if high <= low:
        raise HTTPException(
            status_code=422,
            detail="High temperature must be greater than low temperature."
        )

    updated = update_preferences(current_user.id, updates)

    return {
        "status": "success",
        "message": "Notification preferences updated.",
        "preferences": updated
    }
