"""Run with RUN_INFERENCE_INTEGRATION=1 against local PostgreSQL and Mosquitto."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import socket
import subprocess
import threading
import time
from uuid import uuid4

import pytest
from psycopg import sql

from backend.db.database import get_connection
from backend.services import measurement_service as service

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_INFERENCE_INTEGRATION") != "1",
    reason="Set RUN_INFERENCE_INTEGRATION=1 to use local PostgreSQL and Mosquitto",
)


@pytest.fixture
def database(monkeypatch):
    schema = "inference_test_" + uuid4().hex
    with get_connection() as conn:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        conn.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
        conn.execute(Path("backend/db/schema.sql").read_text())
        conn.execute("INSERT INTO rooms (name, max_capacity, is_active) VALUES ('Test room', 50, TRUE)")

    def connect():
        conn = get_connection()
        conn.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
        return conn

    for module in ["backend.services.measurement_service", "backend.db.room_repository",
                   "backend.db.prediction_repository"]:
        monkeypatch.setattr(module + ".get_connection", connect)
    try:
        yield connect
    finally:
        with get_connection() as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


@pytest.fixture
def measurement():
    return dict(start_cycle_id=1, end_cycle_id=10, timestamp=time.time(),
                total_probes=100, unique_mac_addresses=50, unique_mac_2plus=20,
                unique_mac_3plus=10, probes_rssi_75=60, probes_rssi_80=80)


def counts(connect):
    with connect() as conn:
        return conn.execute(
            "SELECT (SELECT count(*) FROM measurements), (SELECT count(*) FROM predictions)"
        ).fetchone()


def test_concurrent_duplicates_and_api(database, measurement):
    from fastapi.testclient import TestClient
    from backend.api.main import app

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(service.process_measurement, [measurement] * 4))
    assert sum(result is not None for result in results) == 1
    assert counts(database) == (1, 1)
    expected = max(0, round(service.predict_occupancy(measurement, 50)))
    with TestClient(app) as client:
        latest = client.get('/rooms/1/occupancy')
        assert latest.status_code == 200
        assert latest.json()['estimated_people'] == expected
        assert latest.json()['model_version'] == service.MODEL_VERSION
        history = client.get('/rooms/1/predictions')
        assert history.status_code == 200
        assert history.json() == [latest.json()]


def test_rollback_and_retry(database, measurement, monkeypatch):
    original = service.insert_prediction

    def fail(*args):
        raise RuntimeError("Simulated prediction persistence failure")

    monkeypatch.setattr(service, 'insert_prediction', fail)
    with pytest.raises(RuntimeError):
        service.process_measurement(measurement)
    assert counts(database) == (0, 0)
    monkeypatch.setattr(service, 'insert_prediction', original)
    assert service.process_measurement(measurement) is not None
    assert counts(database) == (1, 1)


def test_legacy_measurement(database, measurement):
    with database() as conn:
        service.insert_measurement(conn, measurement, 1)
    assert service.process_measurement(measurement) is not None
    assert service.process_measurement(measurement) is None
    assert counts(database) == (1, 1)


def test_mqtt_delivery(database, measurement):
    import paho.mqtt.client as mqtt
    from backend.mqtt.consumer import on_connect, on_message, TOPIC

    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    broker = subprocess.Popen(['mosquitto', '-p', str(port)],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subscriber = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    publisher = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    subscribed = threading.Event()
    received = threading.Event()
    deliveries = []

    def handle(client, userdata, message):
        on_message(client, userdata, message)
        deliveries.append(message.payload)
        if len(deliveries) == 2:
            received.set()

    subscriber.on_connect = on_connect
    subscriber.on_subscribe = lambda *args: subscribed.set()
    subscriber.on_message = handle
    try:
        deadline = time.monotonic() + 5
        while True:
            try:
                subscriber.connect('127.0.0.1', port)
                break
            except ConnectionRefusedError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.05)
        subscriber.loop_start()
        assert subscribed.wait(5)
        publisher.connect('127.0.0.1', port)
        publisher.loop_start()
        for _ in range(2):
            result = publisher.publish(TOPIC, json.dumps(measurement), qos=1)
            result.wait_for_publish(timeout=5)
            assert result.is_published()
        assert received.wait(10)
        assert counts(database) == (1, 1)
        from fastapi.testclient import TestClient
        from backend.api.main import app

        with TestClient(app) as client:
            response = client.get('/rooms/1/occupancy')
            assert response.status_code == 200
            assert response.json()['estimated_people'] == max(
                0, round(service.predict_occupancy(measurement, 50))
            )
            assert client.get('/rooms/1/predictions').json() == [response.json()]
    finally:
        publisher.disconnect()
        publisher.loop_stop()
        subscriber.disconnect()
        subscriber.loop_stop()
        broker.terminate()
        broker.wait(timeout=5)
