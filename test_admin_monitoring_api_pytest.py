from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.admin import router as admin_router
from app.auth.dependencies import get_current_user
from app.database.models import Base, User, NotificationLog
from app.services import admin_monitoring_service


@pytest.fixture
def test_engine(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(engine)
    monkeypatch.setattr(admin_monitoring_service, "engine", engine)

    yield engine

    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def test_app():
    app = FastAPI()
    app.include_router(admin_router)
    return app


@pytest_asyncio.fixture
async def client(test_app, test_engine):
    async with AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://test",
    ) as test_client:
        yield test_client


@pytest.fixture
def notification_data(test_engine):
    with Session(test_engine, expire_on_commit=False) as session:
        user = User(
            email="admin-test@example.com",
            role="admin",
            is_active=True,
        )
        session.add(user)
        session.flush()

        now = datetime.now(timezone.utc)

        logs = [
            NotificationLog(
                user_id=user.id,
                channel="telegram",
                status="sent",
                message="Sent test",
                attempts=1,
                delivered_at=now,
            ),
            NotificationLog(
                user_id=user.id,
                channel="telegram",
                status="failed",
                message="Retry test",
                error_message="Temporary failure",
                attempts=1,
                next_retry_at=now + timedelta(minutes=2),
            ),
            NotificationLog(
                user_id=user.id,
                channel="telegram",
                status="failed",
                message="Final failure test",
                error_message="Maximum attempts exhausted",
                attempts=4,
            ),
            NotificationLog(
                user_id=user.id,
                channel="telegram",
                status="pending",
                message="Pending test",
                attempts=0,
            ),
        ]

        session.add_all(logs)
        session.commit()

        return user


@pytest.mark.asyncio
async def test_admin_can_get_notification_summary(
    client, test_app, notification_data
):
    test_app.dependency_overrides[get_current_user] = (
        lambda: notification_data
    )

    response = await client.get("/admin/notifications/summary")

    assert response.status_code == 200

    summary = response.json()["summary"]

    assert summary["total"] == 4
    assert summary["sent"] == 1
    assert summary["pending"] == 1
    assert summary["retrying"] == 1
    assert summary["permanently_failed"] == 1

    test_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_admin_can_get_failed_notifications(
    client, test_app, notification_data
):
    test_app.dependency_overrides[get_current_user] = (
        lambda: notification_data
    )

    response = await client.get("/admin/notifications/failures")

    assert response.status_code == 200
    data = response.json()

    assert data["count"] == 2
    assert len(data["notifications"]) == 2
    assert all(
        item["status"] == "failed"
        for item in data["notifications"]
    )

    test_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_normal_user_cannot_access_admin_api(
    client, test_app
):
    normal_user = User(
        id=99,
        email="normal@example.com",
        role="user",
        is_active=True,
    )

    test_app.dependency_overrides[get_current_user] = (
        lambda: normal_user
    )

    response = await client.get("/admin/notifications/summary")

    assert response.status_code == 403

    test_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_missing_token_cannot_access_admin_api(client):
    response = await client.get("/admin/notifications/summary")

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_failed_notifications_pagination(
    client, test_app, notification_data
):
    test_app.dependency_overrides[get_current_user] = (
        lambda: notification_data
    )

    response = await client.get(
        "/admin/notifications/failures?limit=1&offset=0"
    )

    assert response.status_code == 200
    assert response.json()["count"] == 1

    test_app.dependency_overrides.clear()

