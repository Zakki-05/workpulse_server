import uuid
from collections import defaultdict

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.core.security import decode_access_token

ws_router = APIRouter()


class ConnectionManager:
    """In-memory WebSocket connection registry keyed by user_id."""

    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)

    async def connect(self, user_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections[user_id].add(websocket)

    def disconnect(self, user_id: str, websocket: WebSocket) -> None:
        self._connections[user_id].discard(websocket)

    async def send_to_user(self, user_id: uuid.UUID | str, message: dict) -> None:
        for ws in list(self._connections.get(str(user_id), set())):
            try:
                await ws.send_json(message)
            except Exception:
                self.disconnect(str(user_id), ws)


ws_manager = ConnectionManager()


@ws_router.websocket("/ws/v1/notifications")
async def notifications_websocket(
    websocket: WebSocket,
    token: str = Query(...),
) -> None:
    try:
        payload = decode_access_token(token)
        user_id = payload["sub"]
    except Exception:
        await websocket.close(code=1008)
        return

    await ws_manager.connect(user_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(user_id, websocket)
