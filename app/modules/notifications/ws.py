import uuid
from collections import defaultdict

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_access_token
from app.database.session import get_db
from app.modules.auth.repository import AuthRepository

ws_router = APIRouter()


class ConnectionManager:
    """In-memory WebSocket connection registry keyed by user_id."""

    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)

    async def connect(self, user_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections[user_id].add(websocket)

    def disconnect(self, user_id: str, websocket: WebSocket) -> None:
        conns = self._connections.get(user_id)
        if conns is None:
            return
        conns.discard(websocket)
        if not conns:
            self._connections.pop(user_id, None)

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
    token: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> None:
    # Support Authorization header as preferred transport; fall back to query token for browser WS compatibility.
    auth_header = websocket.headers.get("authorization")
    raw_token = token
    if auth_header and auth_header.lower().startswith("bearer "):
        raw_token = auth_header.split(" ", 1)[1].strip()

    if not raw_token:
        await websocket.close(code=1008)
        return

    try:
        payload = decode_access_token(raw_token)
        user_id = uuid.UUID(payload["sub"])
    except Exception:
        await websocket.close(code=1008)
        return

    repo = AuthRepository(db)
    user = await repo.get_user_by_id(user_id)
    if user is None or not user.is_active:
        await websocket.close(code=1008)
        return

    user_id_str = str(user.id)
    await ws_manager.connect(user_id_str, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(user_id_str, websocket)
