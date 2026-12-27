import pytest
from sqlalchemy import text

from app.database.connection import engine


TEST_LOCK_ID = 847291037


def test_postgres_advisory_lock_has_single_owner():
    connection_a = engine.connect()
    connection_b = engine.connect()

    lock_a_acquired = False
    lock_b_acquired = False

    try:
        lock_a_acquired = connection_a.execute(
            text("SELECT pg_try_advisory_lock(:lock_id)"),
            {"lock_id": TEST_LOCK_ID},
        ).scalar_one()

        assert lock_a_acquired is True

        lock_b_acquired = connection_b.execute(
            text("SELECT pg_try_advisory_lock(:lock_id)"),
            {"lock_id": TEST_LOCK_ID},
        ).scalar_one()

        assert lock_b_acquired is False

        unlocked_a = connection_a.execute(
            text("SELECT pg_advisory_unlock(:lock_id)"),
            {"lock_id": TEST_LOCK_ID},
        ).scalar_one()

        assert unlocked_a is True
        lock_a_acquired = False

        lock_b_acquired = connection_b.execute(
            text("SELECT pg_try_advisory_lock(:lock_id)"),
            {"lock_id": TEST_LOCK_ID},
        ).scalar_one()

        assert lock_b_acquired is True

    finally:
        if lock_a_acquired:
            connection_a.execute(
                text("SELECT pg_advisory_unlock(:lock_id)"),
                {"lock_id": TEST_LOCK_ID},
            )

        if lock_b_acquired:
            connection_b.execute(
                text("SELECT pg_advisory_unlock(:lock_id)"),
                {"lock_id": TEST_LOCK_ID},
            )

        connection_a.close()
        connection_b.close()
