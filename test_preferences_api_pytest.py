import pytest
import pytest_asyncio

from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from httpx import ASGITransport, AsyncClient

from app.database.models import Base
from app.main import app
from app.api import auth as auth_api
from app.api import preferences as preferences_api
from app.auth import dependencies as auth_dependencies
from app.scheduler import scheduler_service


@pytest.fixture
def test_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def override_engines(test_engine, monkeypatch):
    monkeypatch.setattr(auth_api, "engine", test_engine)
    monkeypatch.setattr(auth_dependencies, "engine", test_engine)


@pytest.fixture
def test_app(monkeypatch):
    monkeypatch.setattr(scheduler_service, "start_scheduler", lambda: None)
    monkeypatch.setattr(scheduler_service, "stop_scheduler", lambda: None)
    return app


@pytest_asyncio.fixture
async def client(test_app, override_engines):
    transport = ASGITransport(app=test_app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as test_client:
        yield test_client


@pytest_asyncio.fixture
async def auth_headers(client):
    response = await client.post(
        "/auth/register",
        json={
            "email": "preferences@example.com",
            "password": "StrongPass123",
        },
    )
    assert response.status_code == 201

    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_get_preferences_success(client, auth_headers, monkeypatch):
    monkeypatch.setattr(
        preferences_api,
        "get_preferences",
        lambda user_id: {
            "hourly_updates": True,
            "morning_forecast": True,
            "morning_time": "07:00",
        },
    )

    response = await client.get("/preferences", headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert response.json()["preferences"]["morning_time"] == "07:00"


@pytest.mark.asyncio
async def test_update_preferences_success(client, auth_headers, monkeypatch):
    monkeypatch.setattr(
        preferences_api,
        "get_preferences",
        lambda user_id: {
            "high_temperature_threshold": 40.0,
            "low_temperature_threshold": 5.0,
        },
    )

    monkeypatch.setattr(
        preferences_api,
        "update_preferences",
        lambda user_id, updates: {
            **updates,
            "high_temperature_threshold": 40.0,
            "low_temperature_threshold": 5.0,
        },
    )

    response = await client.patch(
        "/preferences",
        json={"hourly_updates": False},
        headers=auth_headers,
    )

    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert response.json()["preferences"]["hourly_updates"] is False


@pytest.mark.asyncio
async def test_empty_preferences_update_returns_400(client, auth_headers):
    response = await client.patch(
        "/preferences",
        json={},
        headers=auth_headers,
    )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_invalid_morning_time_returns_422(client, auth_headers):
    response = await client.patch(
        "/preferences",
        json={"morning_time": "25:90"},
        headers=auth_headers,
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_invalid_temperature_order_returns_422(client, auth_headers):
    response = await client.patch(
        "/preferences",
        json={
            "high_temperature_threshold": 10,
            "low_temperature_threshold": 20,
        },
        headers=auth_headers,
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_get_preferences_without_token_returns_401(client):
    response = await client.get("/preferences")

    assert response.status_code == 401
