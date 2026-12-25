from fastapi import APIRouter, Depends

from app.auth.dependencies import get_current_user
from app.database.models import User
from app.services.telegram_link_service import generate_link_token

router = APIRouter(prefix="/telegram", tags=["Telegram Linking"])


@router.post("/link-token")
def create_telegram_link_token(
    current_user: User = Depends(get_current_user)
):
    result = generate_link_token(current_user.id)

    return {
        "status": "success",
        "message": "Send the following command to the SkyAlert AI Telegram bot within 10 minutes.",
        "telegram_command": f"/link {result['code']}",
        "expires_in_minutes": result["expires_in_minutes"]
    }
