from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.connection import engine
from app.database.models import NotificationLog, User


MAX_ATTEMPTS = 4


def get_notification_summary():
    with Session(engine) as session:
        total = session.scalar(
            select(func.count(NotificationLog.id))
        ) or 0

        sent = session.scalar(
            select(func.count(NotificationLog.id)).where(
                NotificationLog.status == "sent"
            )
        ) or 0

        pending = session.scalar(
            select(func.count(NotificationLog.id)).where(
                NotificationLog.status == "pending",
                NotificationLog.attempts < MAX_ATTEMPTS,
            )
        ) or 0

        retrying = session.scalar(
            select(func.count(NotificationLog.id)).where(
                NotificationLog.status == "failed",
                NotificationLog.next_retry_at.is_not(None),
                NotificationLog.attempts < MAX_ATTEMPTS,
            )
        ) or 0

        permanently_failed = session.scalar(
            select(func.count(NotificationLog.id)).where(
                NotificationLog.status == "failed",
                NotificationLog.attempts >= MAX_ATTEMPTS,
                NotificationLog.next_retry_at.is_(None),
            )
        ) or 0

        return {
            "total": total,
            "sent": sent,
            "pending": pending,
            "retrying": retrying,
            "permanently_failed": permanently_failed,
        }


def get_failed_notifications(limit: int = 50, offset: int = 0):
    with Session(engine) as session:
        statement = (
            select(NotificationLog, User.email)
            .join(User, NotificationLog.user_id == User.id)
            .where(NotificationLog.status == "failed")
            .order_by(NotificationLog.created_at.desc())
            .limit(limit)
            .offset(offset)
        )

        results = session.execute(statement).all()

        return [
            {
                "id": log.id,
                "user_id": log.user_id,
                "user_email": email,
                "alert_id": log.alert_id,
                "channel": log.channel,
                "status": log.status,
                "attempts": log.attempts,
                "error_message": log.error_message,
                "created_at": log.created_at,
                "next_retry_at": log.next_retry_at,
            }
            for log, email in results
        ]
