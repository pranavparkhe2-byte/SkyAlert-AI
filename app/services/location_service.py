from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import engine
from app.database.models import MonitoredLocation, UserLocation
from app.services.geocoding_service import search_location


async def add_location(
    user_id: int,
    city: str,
    country: str | None = None,
    state: str | None = None
):
    places = await search_location(city)

    matches = [
        place for place in places
        if place["name"].casefold() == city.strip().casefold()
    ]

    if country:
        matches = [
            place for place in matches
            if place["country"]
            and place["country"].casefold() == country.strip().casefold()
        ]

    if state:
        matches = [
            place for place in matches
            if place["state"]
            and state.strip().casefold() in place["state"].casefold()
        ]

    if not matches:
        return {
            "status": "not_found",
            "message": f"Location not found: {city}"
        }

    if len(matches) > 1:
        return {
            "status": "selection_required",
            "message": "Multiple locations found. Specify country and state.",
            "locations": matches
        }

    place = matches[0]

    with Session(engine) as session:
        location = session.scalar(
            select(MonitoredLocation).where(
                MonitoredLocation.name == place["name"],
                MonitoredLocation.country == place["country"],
                MonitoredLocation.state == place["state"]
            )
        )

        if location is None:
            location = MonitoredLocation(
                name=place["name"],
                country=place["country"],
                state=place["state"],
                latitude=place["latitude"],
                longitude=place["longitude"],
                timezone=place["timezone"],
                is_active=True
            )
            session.add(location)
            session.flush()
        else:
            location.is_active = True

        user_link = session.scalar(
            select(UserLocation).where(
                UserLocation.user_id == user_id,
                UserLocation.location_id == location.id
            )
        )

        if user_link and user_link.is_active:
            return {
                "status": "already_exists",
                "message": f"{location.name} is already in your locations."
            }

        if user_link:
            user_link.is_active = True
            status = "reactivated"
            message = f"{location.name} monitoring reactivated."
        else:
            user_link = UserLocation(
                user_id=user_id,
                location_id=location.id,
                is_active=True
            )
            session.add(user_link)
            status = "added"
            message = f"{location.name}, {location.country} added successfully."

        session.commit()

        return {
            "status": status,
            "message": message,
            "location_id": location.id
        }


def remove_location(
    user_id: int,
    city: str,
    country: str | None = None
):
    with Session(engine) as session:
        query = (
            select(MonitoredLocation, UserLocation)
            .join(UserLocation, UserLocation.location_id == MonitoredLocation.id)
            .where(
                UserLocation.user_id == user_id,
                UserLocation.is_active.is_(True),
                MonitoredLocation.name.ilike(city.strip())
            )
        )

        if country:
            query = query.where(
                MonitoredLocation.country.ilike(country.strip())
            )

        results = session.execute(query).all()

        if not results:
            return {
                "status": "not_found",
                "message": f"No active location found for {city}."
            }

        if len(results) > 1:
            return {
                "status": "selection_required",
                "message": "Multiple locations found. Specify country.",
                "locations": [
                    {
                        "name": location.name,
                        "state": location.state,
                        "country": location.country
                    }
                    for location, link in results
                ]
            }

        location, user_link = results[0]
        user_link.is_active = False
        session.commit()

        return {
            "status": "removed",
            "message": f"{location.name}, {location.country} removed from your locations."
        }


def list_locations(user_id: int):
    with Session(engine) as session:
        results = session.execute(
            select(MonitoredLocation)
            .join(UserLocation, UserLocation.location_id == MonitoredLocation.id)
            .where(
                UserLocation.user_id == user_id,
                UserLocation.is_active.is_(True)
            )
            .order_by(MonitoredLocation.name)
        ).scalars().all()

        return [
            {
                "id": location.id,
                "name": location.name,
                "state": location.state,
                "country": location.country,
                "timezone": location.timezone
            }
            for location in results
        ]
