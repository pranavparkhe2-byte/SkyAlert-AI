from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.services.command_service import parse_command
from app.services.geocoding_service import search_location
from app.services.weather_service import get_weather
from app.services.weather_formatter import format_weather, format_forecast
from app.services.rain_alert_service import format_rain_alert
from app.services.comparison_service import format_comparison

router = APIRouter()


class CommandRequest(BaseModel):
    message: str
    country: str | None = None
    state: str | None = None


async def resolve_location(city: str, country: str | None = None,
                           state: str | None = None):
    places = await search_location(city)

    exact_matches = [
        p for p in places
        if p["name"].casefold() == city.casefold()
    ]

    if exact_matches:
        places = exact_matches

    if country:
        places = [
            p for p in places
            if p["country"]
            and p["country"].casefold() == country.casefold()
        ]

    if state:
        places = [
            p for p in places
            if p["state"]
            and p["state"].casefold() == state.casefold()
        ]

    if not places:
        raise HTTPException(404, f"Location not found: {city}")

    if len(places) > 1:
        return {
            "status": "location_selection_required",
            "message": f"Multiple locations found for {city}. Specify country or state.",
            "locations": places
        }

    return places[0]


@router.post("/command")
async def process_command(request: CommandRequest):
    parsed = parse_command(request.message)
    command = parsed["command"]

    if command == "help":
        return {
            "status": "success",
            "message": "Commands: Weather Pune, Forecast London, Rain alert Delhi, Compare Pune and Mumbai, Help"
        }

    if command == "invalid":
        return {"status": "invalid", "message": parsed["message"]}

    try:
        if command == "compare":
            city1 = parsed["location1"]
            city2 = parsed["location2"]

            place1 = await resolve_location(city1, request.country)
            place2 = await resolve_location(city2, request.country)

            if place1.get("status") == "location_selection_required":
                return place1

            if place2.get("status") == "location_selection_required":
                return place2

            weather1, weather2 = await __import__("asyncio").gather(
                get_weather(
                    place1["latitude"],
                    place1["longitude"],
                    place1["timezone"]
                ),
                get_weather(
                    place2["latitude"],
                    place2["longitude"],
                    place2["timezone"]
                )
            )

            message = format_comparison(
                place1["name"], place1["country"], weather1,
                place2["name"], place2["country"], weather2
            )

            return {
                "status": "success",
                "command": "compare",
                "locations": [place1, place2],
                "message": message
            }

        if command in ["weather", "forecast", "rain_alert"]:
            city = parsed["location"]
            place = await resolve_location(
                city,
                request.country,
                request.state
            )

            if place.get("status") == "location_selection_required":
                return place

            data = await get_weather(
                place["latitude"],
                place["longitude"],
                place["timezone"]
            )

            if command == "forecast":
                message = format_forecast(
                    place["name"], place["country"], data
                )
            elif command == "rain_alert":
                message = format_rain_alert(
                    place["name"], place["country"], data
                )
            else:
                message = format_weather(
                    place["name"], place["country"], data
                )

            return {
                "status": "success",
                "command": command,
                "location": place,
                "message": message
            }

        return {"status": "invalid", "message": "Unsupported command"}

    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(
            status_code=502,
            detail=f"Weather service error: {str(error)}"
        )

