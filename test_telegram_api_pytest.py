import pytest
import pytest_asyncio

from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from httpx import ASGITransport, AsyncClient

from app.database.models import Base
from app.main import app
from app.api import auth as auth_api
from app.api import telegram as telegram_api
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
            "email": "telegramtest@example.com",
            "password": "StrongPass123",
        },
    )
    assert response.status_code == 201

    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_generate_telegram_link_token(
    client, auth_headers, monkeypatch
):
    monkeypatch.setattr(
        telegram_api,
        "generate_link_token",
        lambda user_id: {
            "code": "TESTCODE123",
            "expires_in_minutes": 10,
        },
    )

    response = await client.post(
        "/telegram/link-token",
        headers=auth_headers,
    )

    assert response.status_code == 200

    data = response.json()
    assert data["status"] == "success"
    assert data["telegram_command"] == "/link TESTCODE123"
    assert data["expires_in_minutes"] == 10


@pytest.mark.asyncio
async def test_generate_telegram_link_token_without_auth(client):
    response = await client.post("/telegram/link-token")

    assert response.status_code == 401
