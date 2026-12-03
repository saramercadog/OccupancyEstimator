# Wi-Fi Occupancy Estimator

An IoT and machine learning system designed to estimate indoor occupancy using passively captured Wi-Fi probe requests. The project combines edge computing, MQTT messaging, relational databases, and regression models to provide the foundation for near-real-time occupancy monitoring in university study spaces.

The goal is to help students determine how busy a space is before visiting, without requiring cameras, user applications, or devices to connect to a monitored network.

## Highlights

- Raspberry Pi sensor with automated 2.4 GHz channel hopping and five-minute feature aggregation.
- Gradient Boosting regression achieving **0.950 cross-validation R²** and **7.075 people MAE** on the calibration dataset.
- MQTT data ingestion with QoS 1 delivery, strict payload validation, and duplicate measurement handling.
- PostgreSQL persistence and FastAPI room management endpoints.
- Daily salted MAC address hashing at the edge; only aggregate measurements are transmitted to the backend.
- Unit tests and a manual MQTT integration test.

## System Architecture

```mermaid
flowchart TD
    A[Wi-Fi probe requests] --> B[Raspberry Pi / TShark]
    B --> C[MAC hashing and parsing]
    C --> D[(Local SQLite)]
    D --> E[Five-minute aggregation]
    E --> F[MQTT publisher]
    F --> G[MQTT broker]
    G --> H[MQTT consumer / Pydantic validation]
    H --> I[(PostgreSQL)]
    J[FastAPI room management] <--> I
    H --> K[Gradient Boosting predictor]
    K --> I
    I --> M[FastAPI occupancy endpoints]
    M -. Planned .-> L[Dashboard]
```

Solid arrows represent implemented data paths. The dashboard is planned. Measurement and prediction writes share a PostgreSQL transaction.

## Data Pipeline

1. **Capture:** TShark captures Wi-Fi probe requests on channels 1, 6, and 11, spending 10 seconds on each channel.
2. **Preprocessing:** Packet metadata is parsed and source MAC addresses are hashed using SHA-256 with a secret-derived daily salt.
3. **Edge storage:** SQLite stores timestamped observations and completed scan cycles, allowing cycle numbering to resume after restart.
4. **Aggregation:** Ten scan cycles form a nominal five-minute window. SQL queries calculate probe counts, unique device identifier counts, repeated identifier counts, and RSSI-filtered counts.
5. **Messaging:** Aggregated measurements are serialized to JSON and published to `occupancy/measurements` using MQTT QoS 1.
6. **Ingestion:** The consumer validates incoming measurements with Pydantic, associates them with the active room, and inserts them into PostgreSQL. Duplicate cycle windows are ignored.

## Machine Learning

The modelling workflow includes data cleaning, exploratory analysis, feature engineering, regression model comparison, and hyperparameter tuning using GridSearchCV.

The calibration dataset contains 144 five-minute observation windows with manually collected headcounts, across spaces with different capacities.

### Tuned model performance

| Prediction target | Model | Cross-validation R² | Cross-validation MAE |
|---|---|---:|---:|
| Headcount | Gradient Boosting | 0.950 | 7.075 people |
| Occupancy ratio | Gradient Boosting | 0.822 | 0.052 (5.2 percentage points) |

Results are from the saved outputs of `ml/03_modelling.ipynb` using five-fold cross-validation. They describe performance on the calibration dataset, not independently validated performance in unseen buildings.

The deployed-model candidate predicts headcount using total probe count, unique hashed MAC counts, repeated identifier counts, RSSI-filtered probe counts, and room capacity. The serialized model and selected feature order are stored in `ml/models/`. The inference module verifies feature order before prediction.

## Technology Stack

| Layer | Technologies |
|---|---|
| Edge sensing | Raspberry Pi, TShark, iw, Python |
| Local storage | SQLite |
| Messaging | MQTT, Paho MQTT |
| Backend | FastAPI, Pydantic, Psycopg |
| Database | PostgreSQL, Docker Compose |
| Machine learning | scikit-learn, pandas, joblib, Jupyter |

## Repository Structure

```text
OccupancyEstimator/
├── pi/
│   ├── capture/          # Packet capture, hashing and SQLite logging
│   ├── processing/       # Feature aggregation and measurement model
│   ├── mqtt/             # MQTT publisher
│   └── main.py           # Sensor orchestration
├── backend/
│   ├── api/              # FastAPI endpoints and validation schemas
│   ├── db/               # PostgreSQL schema and repositories
│   ├── ml/               # Model inference
│   └── mqtt/             # MQTT consumer
├── ml/
│   ├── 01_data_cleaning_and_aggregation.ipynb
│   ├── 02_EDA.ipynb
│   ├── 03_modelling.ipynb
│   └── models/           # Serialized model and selected features
├── data/processed/       # Processed calibration data
├── test/
│   ├── unit/
│   └── integration/
├── compose.yml
└── requirements.txt
```

## Getting Started

### Prerequisites

- Python compatible with the pinned dependencies in `requirements.txt`
- Docker and Docker Compose
- A running MQTT broker (e.g., Mosquitto)
- For live sensing: Raspberry Pi, monitor-mode-capable Wi-Fi adapter, TShark, and `iw`

### 1. Clone and install dependencies

```bash
git clone https://github.com/saramercadog/OccupancyEstimator.git
cd OccupancyEstimator
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure the environment

Create a `.env` file in the project root. Use your own strong secret and database password, and do not commit them.

```dotenv
POSTGRES_PASSWORD=replace_with_password
SECRET_KEY=replace_with_random_secret
MQTT_BROKER_HOST=localhost
MQTT_BROKER_PORT=1883
```

The MQTT modules read environment variables directly; export them in the shell before starting the publisher or consumer. On the Raspberry Pi, use the broker's reachable network address rather than `localhost` if the broker runs on another machine.

### 3. Start PostgreSQL

```bash
docker compose up -d db
```

Initialize a fresh database with the schema:

```bash
docker compose exec -T db psql -U occupancy_user -d occupancy_db -v ON_ERROR_STOP=1 < backend/db/schema.sql
```

Run schema initialization once on a fresh database.

### 4. Start the API

```bash
uvicorn backend.api.main:app --reload
```

Interactive API documentation: http://localhost:8000/docs

Create and activate a room before ingesting measurements:

```bash
curl -X POST http://localhost:8000/rooms \
  -H 'Content-Type: application/json' \
  -d '{"name":"Study Room","max_capacity":50}'

curl -X PUT http://localhost:8000/rooms/1/activate
```

Replace `1` with the ID returned by the creation endpoint.

### 5. Start the MQTT consumer

With your MQTT broker running and the appropriate environment variables exported:

```bash
python -m backend.mqtt.consumer
```

### 6. Start the Raspberry Pi sensor

Install the required capture utilities, configure your Wi-Fi adapter in monitor mode, and set the interface in `pi/capture/config.py` (default: `wlan1`). Ensure the process has permission to execute the required capture and channel-switching commands.

From the project root on the Pi:

```bash
python -m pi.main
```

## API Reference

| Method | Endpoint | Description |
|---|---|---|
| GET | `/` | API status message |
| GET | `/health` | Basic service health response |
| GET | `/rooms` | List configured rooms |
| POST | `/rooms` | Create a room |
| PUT | `/rooms/{room_id}/activate` | Set the active room |
| GET | `/rooms/{room_id}/occupancy` | Latest saved prediction by observation time |
| GET | `/rooms/{room_id}/predictions?limit=100` | Prediction history, newest first (limit 1–1,000) |

The MQTT consumer calls `process_measurement()`, retrieves the active room capacity, runs the model, and commits the measurement and prediction together. Failures roll back both writes. Repeated cycle windows are deduplicated. Replayed legacy measurements without predictions receive predictions using their stored features and room capacity. Headcounts are rounded to integers and floored at zero, with model version `gb_people_v1`.

## Testing

The repository includes tests for aggregation, logging, MQTT publishing and consumption, room management, prediction persistence, and inference. Some tests require a configured database or model dependencies.

A manual MQTT publishing script is available:

```bash
python -m test.integration.manual_mqtt_publish
```

The manual publisher uses a fresh cycle window and valid sample counts on each run.

Install test dependencies and run the unit suite:

```bash
pip install -r requirements-dev.txt
python -m pytest -q test/unit
```

With PostgreSQL running and Mosquitto installed, run the automated inference integration checks:

```bash
RUN_INFERENCE_INTEGRATION=1 python -m pytest -q test/integration/inference_test.py
```

These checks create and remove temporary PostgreSQL schemas and start a temporary local MQTT broker. They exercise the saved model, concurrent duplicates, rollback and retry, legacy measurements, and API retrieval of MQTT-generated predictions.

## Privacy and Limitations

- No network association or packet payload inspection is required for the sensing workflow.
- Source MAC addresses are hashed before SQLite storage; the local database retains pseudonymous per-probe observations, while MQTT transmits aggregate counts only.
- Daily salt rotation reduces persistent identifier linkage but does not guarantee anonymity.
- MAC randomization, device ownership, signal propagation, and differences in probe frequency can affect estimates.
- The current implementation monitors 2.4 GHz channels and supports one active room at a time. Multi-sensor deployments will require sensor identifiers and sensor-scoped deduplication.
- Further calibration and independent evaluation are needed before production deployment.

## Roadmap

- [x] Passive Wi-Fi sensing and local feature aggregation
- [x] Data cleaning, exploratory analysis, and model training
- [x] MQTT publisher and validated consumer
- [x] PostgreSQL measurement persistence and room management API
- [x] Standalone model inference and prediction repository
- [x] Integrate inference and prediction persistence into ingestion
- [x] Implement current occupancy and prediction history endpoints
- [ ] Build an interactive occupancy dashboard
- [ ] Expand to multiple sensors and independently validate new environments
- [ ] Harden deployment, broker security, and monitoring

**Project status:** Active development. Sensing, transactional inference, and occupancy API endpoints are implemented. The dashboard remains in development.
