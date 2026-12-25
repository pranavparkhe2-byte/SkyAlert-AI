import pytest
import pytest_asyncio

from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from httpx import ASGITransport, AsyncClient

from app.database.models import Base
from app.main import app
from app.api import auth as auth_api
from app.api import location as location_api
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
            "email": "locationuser@example.com",
            "password": "StrongPass123",
        },
    )
    assert response.status_code == 201

    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_add_location_success(client, auth_headers, monkeypatch):
    async def fake_add_location(user_id, city, country=None, state=None):
        return {
            "status": "success",
            "location": {
                "name": city,
                "country": country,
                "state": state,
            },
        }

    monkeypatch.setattr(location_api, "add_location", fake_add_location)

    response = await client.post(
        "/locations",
        json={
            "city": "Pune",
            "country": "India",
            "state": "Maharashtra",
        },
        headers=auth_headers,
    )

    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert response.json()["location"]["name"] == "Pune"


@pytest.mark.asyncio
async def test_list_locations_success(client, auth_headers, monkeypatch):
    monkeypatch.setattr(
        location_api,
        "list_locations",
        lambda user_id: [
            {"name": "Pune", "country": "India"},
            {"name": "Mumbai", "country": "India"},
        ],
    )

    response = await client.get("/locations", headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert len(response.json()["locations"]) == 2


@pytest.mark.asyncio
async def test_delete_location_success(client, auth_headers, monkeypatch):
    monkeypatch.setattr(
        location_api,
        "remove_location",
        lambda user_id, city, country=None: {
            "status": "success",
            "message": f"{city} removed",
        },
    )

    response = await client.delete(
        "/locations/Pune",
        headers=auth_headers,
    )

    assert response.status_code == 200
    assert response.json()["status"] == "success"


@pytest.mark.asyncio
async def test_add_unknown_location_returns_404(
    client, auth_headers, monkeypatch
):
    async def fake_add_location(*args, **kwargs):
        return {
            "status": "not_found",
            "message": "Location not found",
        }

    monkeypatch.setattr(location_api, "add_location", fake_add_location)

    response = await client.post(
        "/locations",
        json={"city": "UnknownCity"},
        headers=auth_headers,
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_add_ambiguous_location_returns_409(
    client, auth_headers, monkeypatch
):
    async def fake_add_location(*args, **kwargs):
        return {
            "status": "selection_required",
            "message": "Multiple locations found",
        }

    monkeypatch.setattr(location_api, "add_location", fake_add_location)

    response = await client.post(
        "/locations",
        json={"city": "Springfield"},
        headers=auth_headers,
    )

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_list_locations_without_token_returns_401(client):
    response = await client.get("/locations")

    assert response.status_code == 401
