import json
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from starlette.requests import Request

from app.core.config import Settings
from app.core.redis import set_redis_client
from app.database.session import _build_async_connect_args
from app.middleware.rate_limit import (
    RedisSlidingWindowRateLimiter,
    _extract_client_ip,
)
from app.modules.notifications.ws import WS_NOTIFICATIONS_CHANNEL, ConnectionManager


class _FakeRedisStore:
    """In-memory async Redis simulator for cross-instance rate-limit & Pub/Sub tests."""

    def __init__(self) -> None:
        self.sets: dict[str, list[tuple[str, int]]] = {}
        self.down = False
        self.published: list[tuple[str, str]] = []

    async def eval(
        self,
        _script: str,
        _numkeys: int,
        key: str,
        now_ms: int,
        window_ms: int,
        limit: int,
        member: str,
    ) -> list[int]:
        if self.down:
            raise ConnectionError("Simulated Redis outage")
        cutoff = now_ms - window_ms
        entries = [(m, ts) for m, ts in self.sets.get(key, []) if ts > cutoff]
        if len(entries) >= limit:
            oldest_ts = min(ts for _, ts in entries)
            retry_ms = max(1000, window_ms - (now_ms - oldest_ts))
            self.sets[key] = entries
            return [0, (retry_ms + 999) // 1000]
        entries.append((member, now_ms))
        self.sets[key] = entries
        return [1, 0]

    async def publish(self, channel: str, payload: str) -> int:
        if self.down:
            raise ConnectionError("Simulated Redis outage")
        self.published.append((channel, payload))
        return 1

    async def ping(self) -> bool:
        if self.down:
            raise ConnectionError("Simulated Redis outage")
        return True


def test_db_pool_defaults_and_neon_pooler_prepared_statements() -> None:
    settings = Settings()
    assert settings.DB_POOL_SIZE == 3
    assert settings.DB_MAX_OVERFLOW == 5
    assert settings.DB_POOL_RECYCLE == 300

    assert _build_async_connect_args(
        "postgresql+asyncpg://user:pass@ep-demo-pooler.us-west-2.aws.neon.tech/neondb?ssl=require",
        False,
    ) == {"statement_cache_size": 0}
    assert _build_async_connect_args(
        "postgresql+asyncpg://user:pass@localhost:5432/workpulse",
        True,
    ) == {"statement_cache_size": 0}
    assert _build_async_connect_args(
        "postgresql+asyncpg://user:pass@localhost:5432/workpulse",
        False,
    ) == {}


@pytest.mark.asyncio
async def test_distributed_rate_limit_across_two_instances() -> None:
    shared_redis = _FakeRedisStore()
    instance_1 = RedisSlidingWindowRateLimiter(max_requests=4, window_seconds=60)
    instance_2 = RedisSlidingWindowRateLimiter(max_requests=4, window_seconds=60)

    key = "203.0.113.10:/api/v1/auth/login"
    # Alternate across both instances: 1, 2, 1, 2 all allowed
    for limiter in (instance_1, instance_2, instance_1, instance_2):
        allowed, retry_after = await limiter.check(key, redis_client=shared_redis)
        assert allowed is True
        assert retry_after == 0

    # 5th request on either instance must be rejected
    allowed, retry_after = await instance_1.check(key, redis_client=shared_redis)
    assert allowed is False
    assert retry_after >= 1


@pytest.mark.asyncio
async def test_rate_limiter_fails_open_and_recovers_from_redis_outage() -> None:
    shared_redis = _FakeRedisStore()
    shared_redis.down = True
    limiter = RedisSlidingWindowRateLimiter(max_requests=3, window_seconds=60)

    allowed, _ = await limiter.check("198.51.100.5:/api/v1/auth/login", redis_client=shared_redis)
    assert allowed is True

    # Recover Redis
    shared_redis.down = False
    allowed, _ = await limiter.check("198.51.100.5:/api/v1/auth/login", redis_client=shared_redis)
    assert allowed is True
    assert "wp:rl:198.51.100.5:/api/v1/auth/login" in shared_redis.sets


def test_extract_client_ip_only_trusts_configured_proxies() -> None:
    def _req(peer_ip: str, xff: str | None = None) -> Request:
        headers = [(b"x-forwarded-for", xff.encode())] if xff else []
        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/auth/login",
            "headers": headers,
            "client": (peer_ip, 12345),
        }
        return Request(scope)

    # Trusted proxy (127.0.0.1 is in default TRUSTED_PROXY_IPS)
    assert _extract_client_ip(_req("127.0.0.1", "203.0.113.42, 10.0.0.1")) == "203.0.113.42"
    # Untrusted direct client spoofing X-Forwarded-For must be ignored
    assert _extract_client_ip(_req("198.51.100.9", "1.2.3.4")) == "198.51.100.9"


@pytest.mark.asyncio
async def test_websocket_pubsub_broadcast_across_two_instances() -> None:
    shared_redis = _FakeRedisStore()
    set_redis_client(shared_redis)
    try:
        instance_1 = ConnectionManager()
        instance_2 = ConnectionManager()
        user_id = str(uuid.uuid4())
        ws_client = AsyncMock()
        await instance_1.connect(user_id, ws_client)

        event = {"type": "notification.created", "data": {"title": "Cross-node alert"}}
        # Publish from instance 2
        await instance_2.send_to_user(user_id, event)
        assert len(shared_redis.published) == 1
        channel, raw_payload = shared_redis.published[0]
        assert channel == WS_NOTIFICATIONS_CHANNEL

        # Deliver envelope on instance 1 (what _subscriber_loop executes on listen)
        envelope = json.loads(raw_payload)
        await instance_1.send_to_local_user(envelope["user_id"], envelope["event"])
        ws_client.send_json.assert_awaited_once_with(event)
    finally:
        set_redis_client(None)


@pytest.mark.asyncio
async def test_websocket_falls_back_to_local_when_redis_down() -> None:
    shared_redis = _FakeRedisStore()
    shared_redis.down = True
    set_redis_client(shared_redis)
    try:
        manager = ConnectionManager()
        user_id = str(uuid.uuid4())
        ws_client = AsyncMock()
        await manager.connect(user_id, ws_client)

        event = {"type": "notification.created", "data": {"title": "Local fallback"}}
        await manager.send_to_user(user_id, event)
        ws_client.send_json.assert_awaited_once_with(event)
    finally:
        set_redis_client(None)
