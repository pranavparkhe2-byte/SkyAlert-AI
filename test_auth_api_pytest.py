import pytest
import pytest_asyncio
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from httpx import ASGITransport, AsyncClient

from app.database.models import Base
from app.main import app
from app.api import auth as auth_api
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
    monkeypatch.setattr(
        scheduler_service,
        "start_scheduler",
        lambda: None,
    )
    monkeypatch.setattr(
        scheduler_service,
        "stop_scheduler",
        lambda: None,
    )
    return app


@pytest_asyncio.fixture
async def client(test_app, override_engines):
    transport = ASGITransport(app=test_app)

    async with AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as test_client:
        yield test_client


@pytest.mark.asyncio
async def test_register_user(client):
    response = await client.post(
        "/auth/register",
        json={
            "email": "newuser@example.com",
            "password": "StrongPass123",
            "full_name": "Test User",
        },
    )

    assert response.status_code == 201
    data = response.json()

    assert data["status"] == "success"
    assert data["user"]["email"] == "newuser@example.com"
    assert data["access_token"]
    assert data["token_type"] == "bearer"


@pytest.mark.asyncio
async def test_duplicate_registration_returns_conflict(client):
    payload = {
        "email": "duplicate@example.com",
        "password": "StrongPass123",
    }

    first = await client.post("/auth/register", json=payload)
    second = await client.post("/auth/register", json=payload)

    assert first.status_code == 201
    assert second.status_code == 409


@pytest.mark.asyncio
async def test_login_with_valid_credentials(client):
    await client.post(
        "/auth/register",
        json={
            "email": "login@example.com",
            "password": "StrongPass123",
        },
    )

    response = await client.post(
        "/auth/login",
        json={
            "email": "login@example.com",
            "password": "StrongPass123",
        },
    )

    assert response.status_code == 200
    assert response.json()["access_token"]


@pytest.mark.asyncio
async def test_login_with_wrong_password_returns_401(client):
    await client.post(
        "/auth/register",
        json={
            "email": "wrongpass@example.com",
            "password": "StrongPass123",
        },
    )

    response = await client.post(
        "/auth/login",
        json={
            "email": "wrongpass@example.com",
            "password": "WrongPass123",
        },
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_auth_me_with_valid_token(client):
    registration = await client.post(
        "/auth/register",
        json={
            "email": "profile@example.com",
            "password": "StrongPass123",
            "full_name": "Profile User",
        },
    )

    token = registration.json()["access_token"]

    response = await client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["user"]["email"] == "profile@example.com"


@pytest.mark.asyncio
async def test_auth_me_without_token_returns_401(client):
    response = await client.get("/auth/me")

    assert response.status_code == 401

