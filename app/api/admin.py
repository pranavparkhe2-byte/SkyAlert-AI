from fastapi import APIRouter, Depends, Query

from app.auth.dependencies import get_current_admin
from app.database.models import User
from app.services.admin_monitoring_service import (
    get_notification_summary,
    get_failed_notifications,
)

router = APIRouter(
    prefix="/admin",
    tags=["Admin Monitoring"],
    dependencies=[Depends(get_current_admin)],
)


@router.get("/notifications/summary")
def notification_summary():
    return {
        "status": "success",
        "summary": get_notification_summary(),
    }


@router.get("/notifications/failures")
def failed_notifications(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    notifications = get_failed_notifications(
        limit=limit,
        offset=offset,
    )

    return {
        "status": "success",
        "count": len(notifications),
        "notifications": notifications,
    }
