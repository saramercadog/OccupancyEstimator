from psycopg.rows import dict_row

from backend.db.database import get_connection

def insert_prediction(conn, measurement_id: int, estimated_people: int, model_version: str) -> int | None:

    sql = """
        INSERT INTO predictions (
            measurement_id,
            estimated_people,
            model_version
        )
        VALUES (%s, %s, %s)
        ON CONFLICT (measurement_id) DO NOTHING
        RETURNING id;
    """

    with conn.cursor() as cursor:
        cursor.execute(
            sql,
            (measurement_id,
             estimated_people,
             model_version)
        )

        row = cursor.fetchone()

    if row is None:
        return None

    return row[0]


def get_prediction_history(room_id: int, limit: int = 100) -> list[dict]:
    sql = """
        SELECT p.id, p.measurement_id, m.room_id, p.estimated_people,
               p.model_version, m.timestamp AS observed_at, p.created_at
        FROM predictions p
        JOIN measurements m ON m.id = p.measurement_id
        WHERE m.room_id = %s
        ORDER BY m.timestamp DESC, p.id DESC
        LIMIT %s;
    """

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:
            cursor.execute(sql, (room_id, limit))
            return cursor.fetchall()


def get_latest_prediction(room_id: int) -> dict | None:
    predictions = get_prediction_history(room_id, limit=1)
    return predictions[0] if predictions else None
