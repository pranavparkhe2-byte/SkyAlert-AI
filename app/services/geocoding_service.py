import httpx

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"


async def search_location(city: str):
    params = {
        "name": city,
        "count": 5,
        "language": "en",
        "format": "json"
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.get(GEOCODING_URL, params=params)
        response.raise_for_status()
        data = response.json()

    results = data.get("results", [])

    return [
        {
            "name": place.get("name"),
            "country": place.get("country"),
            "state": place.get("admin1"),
            "latitude": place.get("latitude"),
            "longitude": place.get("longitude"),
            "timezone": place.get("timezone")
        }
        for place in results
    ]
