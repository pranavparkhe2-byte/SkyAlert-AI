import pytest
import pytest_asyncio

from fastapi import FastAPI, Depends
from httpx import ASGITransport, AsyncClient

from app.auth.dependencies import get_current_admin, get_current_user
from app.database.models import User


@pytest.fixture
def admin_test_app():
    test_app = FastAPI()

    @test_app.get("/admin/check")
    def admin_check(current_user: User = Depends(get_current_admin)):
        return {
            "status": "success",
            "role": current_user.role,
        }

    return test_app


@pytest_asyncio.fixture
async def admin_client(admin_test_app):
    async with AsyncClient(
        transport=ASGITransport(app=admin_test_app),
        base_url="http://test",
    ) as client:
        yield client


@pytest.mark.asyncio
async def test_admin_user_is_allowed(admin_test_app, admin_client):
    admin_user = User(
        id=1,
        email="admin@example.com",
        role="admin",
        is_active=True,
    )

    admin_test_app.dependency_overrides[get_current_user] = (
        lambda: admin_user
    )

    response = await admin_client.get("/admin/check")

    assert response.status_code == 200
    assert response.json()["role"] == "admin"

    admin_test_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_normal_user_is_forbidden(admin_test_app, admin_client):
    normal_user = User(
        id=2,
        email="user@example.com",
        role="user",
        is_active=True,
    )

    admin_test_app.dependency_overrides[get_current_user] = (
        lambda: normal_user
    )

    response = await admin_client.get("/admin/check")

    assert response.status_code == 403
    assert response.json()["detail"] == "Admin access required."

    admin_test_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_missing_token_returns_401(admin_client):
    response = await admin_client.get("/admin/check")

    assert response.status_code == 401
