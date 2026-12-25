from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from app.auth.dependencies import get_current_user
from app.database.models import User
from app.services.location_service import (
    add_location,
    remove_location,
    list_locations
)

router = APIRouter(prefix="/locations", tags=["Locations"])


class LocationRequest(BaseModel):
    city: str = Field(min_length=1, max_length=150)
    country: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)

    @field_validator("city")
    @classmethod
    def validate_city(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("City cannot be empty.")
        return value


@router.post("")
async def create_location(
    request: LocationRequest,
    current_user: User = Depends(get_current_user)
):
    result = await add_location(
        current_user.id,
        request.city,
        request.country,
        request.state
    )

    if result["status"] == "not_found":
        raise HTTPException(status_code=404, detail=result["message"])

    if result["status"] == "selection_required":
        raise HTTPException(status_code=409, detail=result)

    return result


@router.get("")
def get_locations(current_user: User = Depends(get_current_user)):
    return {
        "status": "success",
        "locations": list_locations(current_user.id)
    }


@router.delete("/{city}")
def delete_location(
    city: str,
    country: str | None = None,
    current_user: User = Depends(get_current_user)
):
    result = remove_location(current_user.id, city, country)

    if result["status"] == "not_found":
        raise HTTPException(status_code=404, detail=result["message"])

    if result["status"] == "selection_required":
        raise HTTPException(status_code=409, detail=result)

    return result
