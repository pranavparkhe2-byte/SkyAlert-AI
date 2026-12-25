import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import engine
from app.database.models import TelegramLinkToken, TelegramUser


def generate_link_token(user_id: int):
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    now = datetime.now(timezone.utc)

    with Session(engine) as session:
        token = TelegramLinkToken(
            user_id=user_id,
            token_hash=token_hash,
            expires_at=now + timedelta(minutes=10)
        )
        session.add(token)
        session.commit()

    return {
        "code": raw_token,
        "expires_in_minutes": 10
    }


def consume_link_token(raw_token: str, user_data: dict, chat_id: int):
    if not raw_token or not user_data.get("id"):
        return {"status": "invalid"}

    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    telegram_id = user_data["id"]
    now = datetime.now(timezone.utc)

    with Session(engine) as session:
        with session.begin():
            token = session.scalar(
                select(TelegramLinkToken)
                .where(TelegramLinkToken.token_hash == token_hash)
                .with_for_update()
            )

            if not token:
                return {"status": "invalid"}

            if token.consumed_at is not None:
                return {"status": "already_used"}

            expires_at = token.expires_at
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)

            if expires_at <= now:
                return {"status": "expired"}

            website_user_id = token.user_id

            telegram_user = session.scalar(
                select(TelegramUser)
                .where(TelegramUser.telegram_id == telegram_id)
                .with_for_update()
            )

            if telegram_user and telegram_user.user_id is not None:
                if telegram_user.user_id != website_user_id:
                    return {"status": "telegram_already_linked"}
            else:
                existing_account = session.scalar(
                    select(TelegramUser).where(
                        TelegramUser.user_id == website_user_id
                    )
                )
                if existing_account:
                    return {"status": "website_account_already_linked"}

            if telegram_user is None:
                telegram_user = TelegramUser(
                    telegram_id=telegram_id,
                    chat_id=chat_id,
                    username=user_data.get("username"),
                    first_name=user_data.get("first_name"),
                    last_name=user_data.get("last_name"),
                    user_id=website_user_id,
                    is_active=True
                )
                session.add(telegram_user)
            else:
                telegram_user.chat_id = chat_id
                telegram_user.username = user_data.get("username")
                telegram_user.first_name = user_data.get("first_name")
                telegram_user.last_name = user_data.get("last_name")
                telegram_user.user_id = website_user_id
                telegram_user.is_active = True

            token.consumed_at = now

        return {"status": "success"}
