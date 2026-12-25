import asyncio

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database.models import Base, User, MonitoredLocation, UserLocation
import app.services.location_service as location_service


@pytest.fixture
def test_db(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(
        engine,
        tables=[
            User.__table__,
            MonitoredLocation.__table__,
            UserLocation.__table__,
        ],
    )

    with Session(engine) as session:
        session.add_all([
            User(email="location_user_a@test.local"),
            User(email="location_user_b@test.local"),
        ])
        session.commit()

    monkeypatch.setattr(location_service, "engine", engine)

    async def fake_search_location(city):
        return [{
            "name": "London",
            "country": "United Kingdom",
            "state": None,
            "latitude": 51.5072,
            "longitude": -0.1276,
            "timezone": "Europe/London",
        }]

    monkeypatch.setattr(
        location_service,
        "search_location",
        fake_search_location,
    )

    yield engine
    Base.metadata.drop_all(
        engine,
        tables=[
            UserLocation.__table__,
            MonitoredLocation.__table__,
            User.__table__,
        ],
    )
    engine.dispose()


def test_user_can_add_location(test_db):
    result = asyncio.run(
        location_service.add_location(1, "London", "United Kingdom")
    )

    assert result["status"] == "added"
    assert len(location_service.list_locations(1)) == 1


def test_duplicate_location_is_prevented(test_db):
    asyncio.run(location_service.add_location(1, "London", "United Kingdom"))

    result = asyncio.run(
        location_service.add_location(1, "London", "United Kingdom")
    )

    assert result["status"] == "already_exists"
    assert len(location_service.list_locations(1)) == 1


def test_users_have_independent_location_subscriptions(test_db):
    asyncio.run(location_service.add_location(1, "London", "United Kingdom"))
    asyncio.run(location_service.add_location(2, "London", "United Kingdom"))

    location_service.remove_location(1, "London", "United Kingdom")

    assert location_service.list_locations(1) == []
    assert len(location_service.list_locations(2)) == 1


def test_user_can_reactivate_removed_location(test_db):
    asyncio.run(location_service.add_location(1, "London", "United Kingdom"))
    location_service.remove_location(1, "London", "United Kingdom")

    result = asyncio.run(
        location_service.add_location(1, "London", "United Kingdom")
    )

    assert result["status"] == "reactivated"
    assert len(location_service.list_locations(1)) == 1


def test_remove_missing_location_returns_not_found(test_db):
    result = location_service.remove_location(
        1, "London", "United Kingdom"
    )

    assert result["status"] == "not_found"
