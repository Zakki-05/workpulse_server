import asyncio
import json
import logging
import uuid
from collections import defaultdict
from contextlib import suppress

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import get_redis_client
from app.core.security import decode_access_token
from app.database.session import get_db
from app.modules.auth.repository import AuthRepository

logger = logging.getLogger(__name__)

ws_router = APIRouter()

WS_NOTIFICATIONS_CHANNEL = "wp:ws:notifications"


class ConnectionManager:
    """WebSocket connection registry with Redis Pub/Sub cross-instance fan-out."""

    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)
        self._subscriber_task: asyncio.Task[None] | None = None
        self._stopping = False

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

    async def send_to_local_user(self, user_id: uuid.UUID | str, message: dict) -> None:
        """Deliver a message strictly to WebSockets connected to this worker/instance."""
        for ws in list(self._connections.get(str(user_id), set())):
            try:
                await ws.send_json(message)
            except Exception:
                self.disconnect(str(user_id), ws)

    async def send_to_user(self, user_id: uuid.UUID | str, message: dict) -> None:
        """Broadcast to all instances via Redis Pub/Sub (falls back to local delivery)."""
        payload = json.dumps({"user_id": str(user_id), "event": message})
        try:
            client = get_redis_client()
            await client.publish(WS_NOTIFICATIONS_CHANNEL, payload)
        except Exception as exc:
            logger.warning("Redis Pub/Sub publish failed (%s); delivering locally only.", exc)
            await self.send_to_local_user(user_id, message)

    async def _subscriber_loop(self) -> None:
        backoff = 1.0
        while not self._stopping:
            pubsub = None
            try:
                client = get_redis_client()
                pubsub = client.pubsub()
                await pubsub.subscribe(WS_NOTIFICATIONS_CHANNEL)
                backoff = 1.0
                logger.info("Subscribed to Redis WS channel %s", WS_NOTIFICATIONS_CHANNEL)
                async for raw_msg in pubsub.listen():
                    if self._stopping:
                        break
                    if raw_msg.get("type") != "message":
                        continue
                    data = raw_msg.get("data")
                    if not isinstance(data, str):
                        continue
                    try:
                        envelope = json.loads(data)
                        target_user_id = envelope["user_id"]
                        event = envelope["event"]
                    except Exception:
                        continue
                    await self.send_to_local_user(target_user_id, event)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Redis WS subscriber error (%s); reconnecting in %.1fs", exc, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2.0, 30.0)
            finally:
                if pubsub is not None:
                    with suppress(Exception):
                        await pubsub.unsubscribe(WS_NOTIFICATIONS_CHANNEL)
                    with suppress(Exception):
                        await pubsub.aclose()

    def start_subscriber(self) -> None:
        """Start the background Redis Pub/Sub listener (idempotent)."""
        if self._subscriber_task is None or self._subscriber_task.done():
            self._stopping = False
            self._subscriber_task = asyncio.create_task(self._subscriber_loop())

    async def stop_subscriber(self) -> None:
        """Stop the subscriber task and close active WebSocket connections cleanly."""
        self._stopping = True
        if self._subscriber_task is not None:
            self._subscriber_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._subscriber_task
            self._subscriber_task = None

        for user_id in list(self._connections.keys()):
            for ws in list(self._connections.get(user_id, set())):
                with suppress(Exception):
                    await ws.close(code=1001)
                self.disconnect(user_id, ws)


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
