import math

from backend.api.schemas import IncomingMeasurement
from backend.db.database import get_connection
from backend.db.measurement_repository import get_measurement_window, insert_measurement
from backend.db.prediction_repository import insert_prediction
from backend.db.room_repository import get_active_room, get_room_capacity
from backend.ml.predictor import MODEL_VERSION, predict_occupancy


def process_measurement(measurement: dict) -> int | None:
    """Atomically store a measurement and prediction; return None for a duplicate."""
    measurement = IncomingMeasurement.model_validate(measurement).model_dump()
    with get_connection() as conn:
        existing = get_measurement_window(
            conn, measurement["start_cycle_id"], measurement["end_cycle_id"]
        )
        if existing is not None:
            if existing["prediction_id"] is not None:
                return None
            # Complete measurements stored before automated inference was introduced.
            measurement_id = existing["id"]
            capacity = get_room_capacity(conn, existing["room_id"])
            measurement = existing
        else:
            room = get_active_room(conn)
            if room is None:
                raise ValueError("No active room configured")
            capacity = room["max_capacity"]
            measurement_id = insert_measurement(conn, measurement, room["id"])
            if measurement_id is None:
                return None

        estimate = predict_occupancy(measurement, capacity)
        if not math.isfinite(estimate):
            raise ValueError("Model returned a non-finite prediction")
        estimated_people = max(0, round(estimate))
        return insert_prediction(conn, measurement_id, estimated_people, MODEL_VERSION)
