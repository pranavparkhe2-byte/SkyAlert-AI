import httpx
import pytest

from app.services.geocoding_service import search_location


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

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        pass

    async def get(self, url, params=None):
        return self.response


@pytest.mark.asyncio
async def test_search_location_returns_formatted_results(monkeypatch):
    response = MockResponse({
        "results": [{
            "name": "Pune",
            "country": "India",
            "admin1": "Maharashtra",
            "latitude": 18.5204,
            "longitude": 73.8567,
            "timezone": "Asia/Kolkata",
        }]
    })

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: MockAsyncClient(response),
    )

    result = await search_location("Pune")

    assert len(result) == 1
    assert result[0]["name"] == "Pune"
    assert result[0]["country"] == "India"
    assert result[0]["state"] == "Maharashtra"
    assert result[0]["timezone"] == "Asia/Kolkata"


@pytest.mark.asyncio
async def test_search_location_returns_empty_list(monkeypatch):
    response = MockResponse({"results": []})

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: MockAsyncClient(response),
    )

    result = await search_location("UnknownPlace")

    assert result == []


@pytest.mark.asyncio
async def test_search_location_handles_missing_results_key(monkeypatch):
    response = MockResponse({"generationtime_ms": 0.1})

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: MockAsyncClient(response),
    )

    result = await search_location("UnknownPlace")

    assert result == []


@pytest.mark.asyncio
async def test_search_location_propagates_http_error(monkeypatch):
    class ErrorResponse:
        def raise_for_status(self):
            raise httpx.HTTPStatusError(
                "API error",
                request=httpx.Request("GET", "https://example.com"),
                response=httpx.Response(500),
            )

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: MockAsyncClient(ErrorResponse()),
    )

    with pytest.raises(httpx.HTTPStatusError):
        await search_location("Pune")
