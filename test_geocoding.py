import asyncio
from app.services.geocoding_service import search_location

async def main():
    for city in ["Pune", "London", "Tokyo"]:
        print(f"\n--- {city} ---")
        results = await search_location(city)

        for place in results[:3]:
            print(place)

asyncio.run(main())
