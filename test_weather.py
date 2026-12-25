import asyncio
from app.services.geocoding_service import search_location
from app.services.weather_service import get_weather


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

    print("\nLocation:", pune["name"], pune["state"], pune["country"])
    print("Timezone:", weather.get("timezone"))
    print("\nCurrent Weather:")
    print(weather.get("current"))

    print("\nToday's Forecast:")
    print({
        "max_temp": weather["daily"]["temperature_2m_max"][0],
        "min_temp": weather["daily"]["temperature_2m_min"][0],
        "rain_probability": weather["daily"]["precipitation_probability_max"][0],
        "sunrise": weather["daily"]["sunrise"][0],
        "sunset": weather["daily"]["sunset"][0]
    })


asyncio.run(main())
