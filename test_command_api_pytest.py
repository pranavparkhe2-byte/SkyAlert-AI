import pytest
import pytest_asyncio

from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from httpx import ASGITransport, AsyncClient

from app.database.models import Base
from app.main import app
from app.api import auth as auth_api
from app.api import command as command_api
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


def sample_place():
    return {
        "name": "Pune",
        "country": "India",
        "state": "Maharashtra",
        "latitude": 18.5204,
        "longitude": 73.8567,
        "timezone": "Asia/Kolkata",
    }


def sample_weather():
    return {"current": {"temperature_2m": 28}}


@pytest.mark.asyncio
async def test_help_command(client):
    response = await client.post(
        "/command",
        json={"message": "help"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert "Weather Pune" in response.json()["message"]


@pytest.mark.asyncio
async def test_invalid_command(client):
    response = await client.post(
        "/command",
        json={"message": "hello"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "invalid"


@pytest.mark.asyncio
async def test_weather_command_success(client, monkeypatch):
    async def mock_search_location(city):
        return [sample_place()]

    async def mock_get_weather(latitude, longitude, timezone):
        return sample_weather()

    monkeypatch.setattr(command_api, "search_location", mock_search_location)
    monkeypatch.setattr(command_api, "get_weather", mock_get_weather)
    monkeypatch.setattr(
        command_api,
        "format_weather",
        lambda name, country, data: "Pune weather report",
    )

    response = await client.post(
        "/command",
        json={"message": "Weather Pune"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert response.json()["command"] == "weather"
    assert response.json()["message"] == "Pune weather report"


@pytest.mark.asyncio
async def test_forecast_command_success(client, monkeypatch):
    async def mock_search_location(city):
        return [sample_place()]

    async def mock_get_weather(latitude, longitude, timezone):
        return sample_weather()

    monkeypatch.setattr(command_api, "search_location", mock_search_location)
    monkeypatch.setattr(command_api, "get_weather", mock_get_weather)
    monkeypatch.setattr(
        command_api,
        "format_forecast",
        lambda name, country, data: "Pune forecast report",
    )

    response = await client.post(
        "/command",
        json={"message": "Forecast Pune"},
    )

    assert response.status_code == 200
    assert response.json()["command"] == "forecast"
    assert response.json()["message"] == "Pune forecast report"


@pytest.mark.asyncio
async def test_rain_alert_command_success(client, monkeypatch):
    async def mock_search_location(city):
        return [sample_place()]

    async def mock_get_weather(latitude, longitude, timezone):
        return sample_weather()

    monkeypatch.setattr(command_api, "search_location", mock_search_location)
    monkeypatch.setattr(command_api, "get_weather", mock_get_weather)
    monkeypatch.setattr(
        command_api,
        "format_rain_alert",
        lambda name, country, data: "Pune rain alert report",
    )

    response = await client.post(
        "/command",
        json={"message": "Rain alert Pune"},
    )

    assert response.status_code == 200
    assert response.json()["command"] == "rain_alert"
    assert response.json()["message"] == "Pune rain alert report"


@pytest.mark.asyncio
async def test_compare_command_success(client, monkeypatch):
    async def mock_search_location(city):
        place = sample_place()
        place["name"] = city
        return [place]

    async def mock_get_weather(latitude, longitude, timezone):
        return sample_weather()

    monkeypatch.setattr(command_api, "search_location", mock_search_location)
    monkeypatch.setattr(command_api, "get_weather", mock_get_weather)
    monkeypatch.setattr(
        command_api,
        "format_comparison",
        lambda *args: "Pune vs Mumbai comparison",
    )

    response = await client.post(
        "/command",
        json={"message": "Compare Pune and Mumbai"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert response.json()["command"] == "compare"
    assert len(response.json()["locations"]) == 2


@pytest.mark.asyncio
async def test_location_not_found_returns_404(client, monkeypatch):
    async def mock_search_location(city):
        return []

    monkeypatch.setattr(command_api, "search_location", mock_search_location)

    response = await client.post(
        "/command",
        json={"message": "Weather UnknownCity"},
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_ambiguous_location_requires_selection(client, monkeypatch):
    async def mock_search_location(city):
        first = sample_place()
        second = sample_place()
        second["country"] = "United States"
        second["state"] = "California"
        return [first, second]

    monkeypatch.setattr(command_api, "search_location", mock_search_location)

    response = await client.post(
        "/command",
        json={"message": "Weather Springfield"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "location_selection_required"
    assert len(response.json()["locations"]) == 2


@pytest.mark.asyncio
async def test_weather_provider_failure_returns_502(client, monkeypatch):
    async def mock_search_location(city):
        return [sample_place()]

    async def mock_get_weather(latitude, longitude, timezone):
        raise RuntimeError("Provider unavailable")

    monkeypatch.setattr(command_api, "search_location", mock_search_location)
    monkeypatch.setattr(command_api, "get_weather", mock_get_weather)

    response = await client.post(
        "/command",
        json={"message": "Weather Pune"},
    )

    assert response.status_code == 502


@pytest.mark.asyncio
async def test_command_endpoint_is_public(client):
    response = await client.post(
        "/command",
        json={"message": "help"},
    )

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_missing_message_returns_422(client):
    response = await client.post(
        "/command",
        json={},
    )

    assert response.status_code == 422
