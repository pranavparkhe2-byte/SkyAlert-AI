import httpx
import pytest

from app.services.weather_service import get_weather, WEATHER_URL


class MockResponse:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


class MockAsyncClient:
    def __init__(self, response):
        self.response = response
        self.request_url = None
        self.request_params = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        pass

    async def get(self, url, params=None):
        self.request_url = url
        self.request_params = params
        return self.response


@pytest.mark.asyncio
async def test_get_weather_returns_api_response(monkeypatch):
    weather_data = {
        "timezone": "Asia/Kolkata",
        "current": {
            "temperature_2m": 28,
            "relative_humidity_2m": 60,
            "weather_code": 2,
        },
        "hourly": {
            "temperature_2m": [28, 29],
        },
        "daily": {
            "temperature_2m_max": [32, 31],
        },
    }

    mock_client = MockAsyncClient(MockResponse(weather_data))

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: mock_client,
    )

    result = await get_weather(18.5204, 73.8567, "Asia/Kolkata")

    assert result == weather_data
    assert result["timezone"] == "Asia/Kolkata"
    assert result["current"]["temperature_2m"] == 28


@pytest.mark.asyncio
async def test_get_weather_uses_correct_request_parameters(monkeypatch):
    mock_client = MockAsyncClient(MockResponse({"current": {}}))

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: mock_client,
    )

    await get_weather(18.5204, 73.8567, "Asia/Kolkata")

    assert mock_client.request_url == WEATHER_URL
    assert mock_client.request_params["latitude"] == 18.5204
    assert mock_client.request_params["longitude"] == 73.8567
    assert mock_client.request_params["timezone"] == "Asia/Kolkata"
    assert mock_client.request_params["forecast_days"] == 2
    assert "temperature_2m" in mock_client.request_params["current"]
    assert "precipitation_probability" in mock_client.request_params["hourly"]


@pytest.mark.asyncio
async def test_get_weather_propagates_http_error(monkeypatch):
    class ErrorResponse:
        def raise_for_status(self):
            raise httpx.HTTPStatusError(
                "Weather API error",
                request=httpx.Request("GET", WEATHER_URL),
                response=httpx.Response(500),
            )

    mock_client = MockAsyncClient(ErrorResponse())

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: mock_client,
    )

    with pytest.raises(httpx.HTTPStatusError):
        await get_weather(18.5204, 73.8567, "Asia/Kolkata")
