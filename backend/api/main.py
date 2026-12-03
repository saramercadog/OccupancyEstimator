from fastapi import FastAPI, HTTPException, Path, Query
from backend.db.room_repository import get_rooms_db, create_room_db, activate_room_db, get_room_db
from backend.db.prediction_repository import get_latest_prediction, get_prediction_history
from backend.api.schemas import RoomCreate, RoomResponse, PredictionResponse

app = FastAPI()


@app.get("/rooms/{room_id}/occupancy", response_model=PredictionResponse)
def get_occupancy(room_id: int = Path(gt=0)):
    if get_room_db(room_id) is None:
        raise HTTPException(status_code=404, detail="Room not found")
    prediction = get_latest_prediction(room_id)
    if prediction is None:
        raise HTTPException(status_code=404, detail="No predictions available for this room")
    return prediction


@app.get("/rooms/{room_id}/predictions", response_model=list[PredictionResponse])
def get_predictions(
    room_id: int = Path(gt=0),
    limit: int = Query(default=100, ge=1, le=1000),
):
    if get_room_db(room_id) is None:
        raise HTTPException(status_code=404, detail="Room not found")
    return get_prediction_history(room_id, limit=limit)


@app.get("/")
def root():
    return {"message": "Occupancy API is running!"}

@app.get("/health")
def health_check():
    return {"status": "healthy"}

@app.post("/rooms", response_model=RoomResponse, status_code=201)
def create_room(room: RoomCreate):
    created_room = create_room_db(room.name, room.max_capacity)
    return created_room

@app.get("/rooms", response_model=list[RoomResponse])
def get_rooms():
    return get_rooms_db()

@app.put("/rooms/{room_id}/activate", response_model=RoomResponse)
def activate_room(room_id: int):
    room = activate_room_db(room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    return room
