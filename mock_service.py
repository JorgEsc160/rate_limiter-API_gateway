# A tiny backend service used to test the gateway locally.
# Run it with: uvicorn mock_service:app --port 8001

from fastapi import FastAPI, HTTPException

app = FastAPI(title="Mock Users Service")

USERS = {
    1: {"id": 1, "name": "Ada"},
    2: {"id": 2, "name": "Linus"},
}


@app.get("/")
async def list_users() -> list[dict]:
    return list(USERS.values())


@app.get("/{user_id}")
async def get_user(user_id: int) -> dict:
    if user_id not in USERS:
        raise HTTPException(status_code=404, detail="User not found")
    return USERS[user_id]
