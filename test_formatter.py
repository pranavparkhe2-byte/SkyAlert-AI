import asyncio
from app.services.geocoding_service import search_location
from app.services.weather_service import get_weather
from app.services.weather_formatter import format_weather


async def main():
    places = await search_location("Pune")

    pune = next(
        place for place in places
        if place["country"] == "India"
        and place["state"] == "Maharashtra"
    )

    weather = await get_weather(
        pune["latitude"],
        pune["longitude"],
        pune["timezone"]
    )

    message = format_weather(
        pune["name"],
        pune["country"],
        weather
    )

    print("\n" + message)


asyncio.run(main())
