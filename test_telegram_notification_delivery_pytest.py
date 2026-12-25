from datetime import datetime, timezone
from unittest.mock import AsyncMock, Mock

import pytest

from app.services import telegram_notification_service as notification_service


@pytest.mark.asyncio
async def test_delivery_success(monkeypatch):
    monkeypatch.setattr(
        notification_service, "create_notification_if_missing", Mock()
    )
    monkeypatch.setattr(
        notification_service, "claim_notification", Mock(return_value=1)
    )
    send_mock = AsyncMock()
    monkeypatch.setattr(
        notification_service, "send_telegram_notification", send_mock
    )
    update_mock = Mock(return_value=(True, None))
    monkeypatch.setattr(
        notification_service, "update_notification_result", update_mock
    )

    result = await notification_service.deliver_to_one_subscriber(
        101, 12345, 501, "Test weather alert"
    )

    assert result == "sent"
    send_mock.assert_awaited_once()
    update_mock.assert_called_once()


@pytest.mark.asyncio
async def test_delivery_retries_then_succeeds(monkeypatch):
    monkeypatch.setattr(
        notification_service, "create_notification_if_missing", Mock()
    )
    claim_mock = Mock(side_effect=[1, 2])
    monkeypatch.setattr(
        notification_service, "claim_notification", claim_mock
    )

    send_mock = AsyncMock(
        side_effect=[RuntimeError("Temporary failure"), None]
    )
    monkeypatch.setattr(
        notification_service, "send_telegram_notification", send_mock
    )

    retry_at = datetime.now(timezone.utc)
    update_mock = Mock(side_effect=[(True, retry_at), (True, None)])
    monkeypatch.setattr(
        notification_service, "update_notification_result", update_mock
    )

    sleep_mock = AsyncMock()
    monkeypatch.setattr(notification_service.asyncio, "sleep", sleep_mock)

    result = await notification_service.deliver_to_one_subscriber(
        102, 12346, 502, "Retry test"
    )

    assert result == "sent"
    assert send_mock.await_count == 2
    assert update_mock.call_count == 2
    sleep_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_delivery_fails_after_max_attempts(monkeypatch):
    monkeypatch.setattr(
        notification_service, "create_notification_if_missing", Mock()
    )

    attempts = notification_service.MAX_ATTEMPTS
    claim_mock = Mock(side_effect=list(range(1, attempts + 1)))
    monkeypatch.setattr(
        notification_service, "claim_notification", claim_mock
    )

    send_mock = AsyncMock(side_effect=RuntimeError("Telegram unavailable"))
    monkeypatch.setattr(
        notification_service, "send_telegram_notification", send_mock
    )

    update_mock = Mock(
        side_effect=[
            (True, datetime.now(timezone.utc))
            if attempt < attempts
            else (True, None)
            for attempt in range(1, attempts + 1)
        ]
    )
    monkeypatch.setattr(
        notification_service, "update_notification_result", update_mock
    )

    sleep_mock = AsyncMock()
    monkeypatch.setattr(notification_service.asyncio, "sleep", sleep_mock)

    result = await notification_service.deliver_to_one_subscriber(
        103, 12347, 503, "Maximum retry test"
    )

    assert result == "failed"
    assert send_mock.await_count == attempts
    assert update_mock.call_count == attempts
    assert sleep_mock.await_count == attempts - 1


@pytest.mark.asyncio
async def test_stale_worker_returns_skipped(monkeypatch):
    monkeypatch.setattr(
        notification_service, "create_notification_if_missing", Mock()
    )
    monkeypatch.setattr(
        notification_service, "claim_notification", Mock(return_value=1)
    )
    monkeypatch.setattr(
        notification_service,
        "send_telegram_notification",
        AsyncMock(),
    )
    monkeypatch.setattr(
        notification_service,
        "update_notification_result",
        Mock(return_value=(False, None)),
    )

    result = await notification_service.deliver_to_one_subscriber(
        104, 12348, 504, "Stale worker test"
    )

    assert result == "skipped"
