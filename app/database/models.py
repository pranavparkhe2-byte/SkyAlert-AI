from datetime import date, datetime, timezone

from sqlalchemy import (
    String,
    Float,
    Boolean,
    DateTime,
    Integer,
    BigInteger,
    ForeignKey,
    Text,
    Index,
    Date,
    UniqueConstraint,
    text,
    JSON,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


# --------------------------------------------------
# 1. WEBSITE USERS
# --------------------------------------------------

class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    full_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    role: Mapped[str] = mapped_column(
        String(20), default="user", server_default="user", nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    auth_identities: Mapped[list["UserAuthIdentity"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    locations: Mapped[list["UserLocation"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    notification_preferences: Mapped["NotificationPreference | None"] = relationship(back_populates="user", cascade="all, delete-orphan", uselist=False)
    telegram_accounts: Mapped[list["TelegramUser"]] = relationship(back_populates="user")
    telegram_link_tokens: Mapped[list["TelegramLinkToken"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    notification_logs: Mapped[list["NotificationLog"]] = relationship(back_populates="user")


class UserAuthIdentity(Base):
    __tablename__ = "user_auth_identities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(30), nullable=False)
    provider_subject: Mapped[str] = mapped_column(String(255), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    user: Mapped["User"] = relationship(back_populates="auth_identities")

    __table_args__ = (
        UniqueConstraint("provider", "provider_subject", name="uq_auth_provider_subject"),
    )


# --------------------------------------------------
# 2. GLOBAL LOCATION CATALOGUE
# --------------------------------------------------

class MonitoredLocation(Base):
    __tablename__ = "monitored_locations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    country: Mapped[str] = mapped_column(String(100), nullable=False)
    state: Mapped[str | None] = mapped_column(String(100), nullable=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    timezone: Mapped[str] = mapped_column(String(100), nullable=False)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    alerts: Mapped[list["WeatherAlert"]] = relationship(back_populates="location", cascade="all, delete-orphan")
    user_links: Mapped[list["UserLocation"]] = relationship(back_populates="location")
    weather_cache: Mapped["WeatherCache | None"] = relationship(back_populates="location", uselist=False)


class UserLocation(Base):
    __tablename__ = "user_locations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    location_id: Mapped[int] = mapped_column(ForeignKey("monitored_locations.id", ondelete="CASCADE"), nullable=False)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    user: Mapped["User"] = relationship(back_populates="locations")
    location: Mapped["MonitoredLocation"] = relationship(back_populates="user_links")

    __table_args__ = (
        UniqueConstraint("user_id", "location_id", name="uq_user_location"),
    )


# --------------------------------------------------
# 3. NOTIFICATION PREFERENCES
# --------------------------------------------------

class NotificationPreference(Base):
    __tablename__ = "notification_preferences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)

    hourly_updates: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    morning_forecast: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    morning_time: Mapped[str] = mapped_column(String(5), default="07:00", nullable=False)

    rain_alerts: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    temperature_alerts: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    severe_weather_alerts: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    humidity_alerts: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    wind_alerts: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    rain_probability_threshold: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    high_temperature_threshold: Mapped[float] = mapped_column(Float, default=40.0, nullable=False)
    low_temperature_threshold: Mapped[float] = mapped_column(Float, default=5.0, nullable=False)
    humidity_threshold: Mapped[int] = mapped_column(Integer, default=85, nullable=False)
    wind_speed_threshold: Mapped[float] = mapped_column(Float, default=50.0, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    user: Mapped["User"] = relationship(back_populates="notification_preferences")


# --------------------------------------------------
# 4. TELEGRAM INTEGRATION
# --------------------------------------------------

class TelegramUser(Base):
    __tablename__ = "telegram_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False, index=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)

    username: Mapped[str | None] = mapped_column(String(100), nullable=True)
    first_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    last_name: Mapped[str | None] = mapped_column(String(150), nullable=True)

    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True, unique=True
    )

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    consent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    user: Mapped["User | None"] = relationship(back_populates="telegram_accounts")


class TelegramLinkToken(Base):
    __tablename__ = "telegram_link_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    token_hash: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    user: Mapped["User"] = relationship(back_populates="telegram_link_tokens")


# --------------------------------------------------
# 5. WEATHER CACHE
# --------------------------------------------------

class WeatherCache(Base):
    __tablename__ = "weather_cache"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    location_id: Mapped[int] = mapped_column(
        ForeignKey("monitored_locations.id", ondelete="CASCADE"),
        unique=True,
        nullable=False
    )

    weather_data: Mapped[dict] = mapped_column(JSON, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    location: Mapped["MonitoredLocation"] = relationship(back_populates="weather_cache")


# --------------------------------------------------
# 6. EXISTING WEATHER ALERTS
# --------------------------------------------------

class WeatherAlert(Base):
    __tablename__ = "weather_alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    location_id: Mapped[int] = mapped_column(ForeignKey("monitored_locations.id", ondelete="CASCADE"), nullable=False)

    alert_type: Mapped[str] = mapped_column(String(50), nullable=False)
    severity: Mapped[str] = mapped_column(String(30), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)

    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    location: Mapped["MonitoredLocation"] = relationship(back_populates="alerts")


Index("ix_weather_alerts_location_id", WeatherAlert.location_id)
Index("ix_weather_alerts_observed_at", WeatherAlert.observed_at)


# --------------------------------------------------
# 7. NOTIFICATION DELIVERY LOGS
# --------------------------------------------------

class NotificationLog(Base):
    __tablename__ = "notification_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    alert_id: Mapped[int | None] = mapped_column(ForeignKey("weather_alerts.id", ondelete="SET NULL"), nullable=True)
    morning_forecast_log_id: Mapped[int | None] = mapped_column(
        ForeignKey("morning_forecast_logs.id", ondelete="CASCADE"),
        nullable=True,
    )

    channel: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped["User"] = relationship(back_populates="notification_logs")

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "alert_id",
            "channel",
            name="uq_notification_user_alert_channel",
        ),
        Index(
            "uq_notification_user_morning_forecast_channel",
            "user_id",
            "morning_forecast_log_id",
            "channel",
            unique=True,
            postgresql_where=text("morning_forecast_log_id IS NOT NULL"),
        ),
    )


# --------------------------------------------------
# 8. EXISTING MORNING FORECAST LOGS
# --------------------------------------------------

class MorningForecastLog(Base):
    __tablename__ = "morning_forecast_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    location_id: Mapped[int] = mapped_column(ForeignKey("monitored_locations.id", ondelete="CASCADE"), nullable=False)

    forecast_date: Mapped[date] = mapped_column(Date, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint("location_id", "forecast_date", name="uq_morning_forecast_location_date"),
    )


