from app.services.geocoding_service import search_location
from app.services.weather_service import get_weather
from app.alerts.alert_engine import evaluate_weather_alerts
import asyncio
import json

async def main():
    places = await search_location("Pune")
    place = next(
        p for p in places
        if p["name"].casefold() == "pune"
        and p["country"] == "India"
    )

    weather = await get_weather(
        place["latitude"],
        place["longitude"],
        place["timezone"]
    )

    result = evaluate_weather_alerts(
        weather,
        place["name"],
        place["country"]
    )

    print(json.dumps(result, indent=4))

asyncio.run(main())
