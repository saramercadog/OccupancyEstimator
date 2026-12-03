from datetime import datetime, timezone

from psycopg.rows import dict_row

def insert_measurement(conn, measurement: dict, room_id: int) -> int | None:
    sql = """
        INSERT INTO measurements (
            room_id,
            start_cycle_id,
            end_cycle_id,
            timestamp,
            total_probes,
            unique_mac_addresses,
            unique_mac_2plus,
            unique_mac_3plus,
            probes_rssi_75,
            probes_rssi_80
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (start_cycle_id, end_cycle_id) DO NOTHING
        RETURNING id;
    """

    values = (
        room_id,
        measurement["start_cycle_id"],
        measurement["end_cycle_id"],
        datetime.fromtimestamp(measurement["timestamp"], tz=timezone.utc),
        measurement["total_probes"],
        measurement["unique_mac_addresses"],
        measurement["unique_mac_2plus"],
        measurement["unique_mac_3plus"],
        measurement["probes_rssi_75"],
        measurement["probes_rssi_80"],
    )

    with conn.cursor() as cursor:
        cursor.execute(sql, values)
        row = cursor.fetchone()

    return row[0] if row is not None else None

def get_measurement_window(conn, start_cycle_id: int, end_cycle_id: int) -> dict | None:
    with conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """
            SELECT m.*, p.id AS prediction_id
            FROM measurements m
            LEFT JOIN predictions p ON p.measurement_id = m.id
            WHERE m.start_cycle_id = %s AND m.end_cycle_id = %s
            FOR UPDATE OF m;
            """,
            (start_cycle_id, end_cycle_id),
        )
        return cursor.fetchone()
