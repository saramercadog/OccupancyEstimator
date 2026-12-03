from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from backend.db.prediction_repository import (
    get_latest_prediction,
    get_prediction_history,
    insert_prediction,
)


@pytest.mark.parametrize("row, expected", [((12,), 12), (None, None)])
def test_insert_prediction(row, expected):
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = row

    assert insert_prediction(conn, 5, 7, "gb_people_v1") == expected
    sql, params = cursor.execute.call_args.args
    assert params == (5, 7, "gb_people_v1")
    assert "ON CONFLICT (measurement_id) DO NOTHING" in sql
    conn.commit.assert_not_called()
    conn.rollback.assert_not_called()


@pytest.mark.parametrize("has_predictions", [True, False])
def test_prediction_reads(has_predictions):
    prediction = {
        "id": 12,
        "measurement_id": 5,
        "room_id": 2,
        "estimated_people": 7,
        "model_version": "gb_people_v1",
        "observed_at": datetime(2026, 12, 2, tzinfo=timezone.utc),
        "created_at": datetime(2026, 12, 2, tzinfo=timezone.utc),
    }
    rows = [prediction] if has_predictions else []
    with patch("backend.db.prediction_repository.get_connection") as connect:
        cursor = connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        cursor.fetchall.return_value = rows

        assert get_prediction_history(2, limit=20) == rows
        sql, params = cursor.execute.call_args.args
        assert params == (2, 20)
        assert "WHERE m.room_id = %s" in sql
        assert "ORDER BY m.timestamp DESC, p.id DESC" in sql

        assert get_latest_prediction(2) == (prediction if has_predictions else None)
        assert cursor.execute.call_args.args[1] == (2, 1)
