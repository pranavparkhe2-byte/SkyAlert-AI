import asyncio

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import engine
from app.database.models import MonitoredLocation
from app.services.geocoding_service import search_location


async def seed_pune():
    places = await search_location("Pune")

    matches = [
        place for place in places
        if place["name"].casefold() == "pune"
        and place["country"] == "India"
        and place["state"] == "Maharashtra"
    ]

    if not matches:
        raise RuntimeError("Pune, Maharashtra, India not found.")

    place = matches[0]

    with Session(engine) as session:
        existing = session.scalar(
            select(MonitoredLocation).where(
                MonitoredLocation.name == place["name"],
                MonitoredLocation.country == place["country"],
                MonitoredLocation.state == place["state"]
            )
        )

        if existing:
            print("Pune is already present in monitored locations.")
            return

        location = MonitoredLocation(
            name=place["name"],
            country=place["country"],
            state=place["state"],
            latitude=place["latitude"],
            longitude=place["longitude"],
            timezone=place["timezone"]
        )

        session.add(location)
        session.commit()

        print("Default location added successfully:")
        print(f"{location.name}, {location.state}, {location.country}")


if __name__ == "__main__":
    asyncio.run(seed_pune())
