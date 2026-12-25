from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query

from app.services.geocoding_service import search_location
from app.services.weather_service import get_weather
from app.services.weather_formatter import format_weather

from app.api.command import router as command_router
from app.api.location import router as location_router
from app.api.auth import router as auth_router
from app.api.preferences import router as preferences_router
from app.api.telegram import router as telegram_router
from app.api.admin import router as admin_router

from app.scheduler.scheduler_service import (
    start_scheduler,
    stop_scheduler
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("[SkyAlert AI] Starting application...")
    start_scheduler()

    yield

    print("[SkyAlert AI] Shutting down application...")
    stop_scheduler()


app = FastAPI(
    title="SkyAlert AI",
    description="Global Weather Intelligence Platform with Telegram Integration",
    version="1.0.0",
    lifespan=lifespan
)

app.include_router(command_router)
app.include_router(location_router)
app.include_router(auth_router)
app.include_router(preferences_router)
app.include_router(telegram_router)
app.include_router(admin_router)


@app.get("/")
async def home():
    return {
        "project": "SkyAlert AI",
        "status": "running"
    }


@app.get("/health")
async def health():
    return {"status": "healthy"}


@app.get("/weather")
async def weather(
    city: str = Query(..., min_length=2),
    country: str | None = None,
    state: str | None = None
):
    try:
        places = await search_location(city)

        if not places:
            raise HTTPException(404, "Location not found")

        exact_matches = [
            place for place in places
            if place["name"].casefold() == city.strip().casefold()
        ]

        if exact_matches:
            places = exact_matches

        if country:
            places = [
                place for place in places
                if place["country"]
                and place["country"].casefold() == country.strip().casefold()
            ]

        if state:
            places = [
                place for place in places
                if place["state"]
                and place["state"].casefold() == state.strip().casefold()
            ]

        if not places:
            raise HTTPException(404, "No matching location found")

        if len(places) > 1:
            return {
                "status": "location_selection_required",
                "message": "Multiple locations found. Specify country or state.",
                "locations": places
            }

        place = places[0]

        data = await get_weather(
            place["latitude"],
            place["longitude"],
            place["timezone"]
        )

        message = format_weather(
            place["name"],
            place["country"],
            data
        )

        return {
            "status": "success",
            "location": place,
            "weather": data,
            "message": message
        }

    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(
            status_code=502,
            detail=f"Weather service error: {str(error)}"
        )
