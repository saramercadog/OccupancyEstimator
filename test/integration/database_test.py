import os

import psycopg
import pytest


@pytest.fixture
def db_connection():
    url = os.environ.get("TEST_DATABASE_URL")

    if not url:
        pytest.skip("TEST_DATABASE_URL not configured")

    if "occupancy_test" not in url:
        raise RuntimeError("Refusing to test against a non-test database")

    with psycopg.connect(url) as conn:
        yield conn


def test_transaction_rollback(db_connection):
    conn = db_connection

    with conn.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM rooms")
        count_before = cursor.fetchone()[0]

    with pytest.raises(RuntimeError):
        with conn.transaction():
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO rooms (name, max_capacity)
                    VALUES (%s, %s)
                    """,
                    ("Rollback Test Room", 20),
                )

            raise RuntimeError("Simulated failure")

    with conn.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM rooms")
        count_after = cursor.fetchone()[0]

    assert count_after == count_before