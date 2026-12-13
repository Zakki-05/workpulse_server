import logging
import time
import uuid
from collections import defaultdict, deque

from fastapi import status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import get_settings
from app.core.redis import get_redis_client

logger = logging.getLogger(__name__)

# Atomic sliding-window Lua script:
# KEYS[1] = sorted-set key
# ARGV[1] = current timestamp (ms)
# ARGV[2] = window size (ms)
# ARGV[3] = max requests allowed
# ARGV[4] = unique member id
# Returns {allowed (1/0), retry_after_seconds}
_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]
local cutoff = now - window

redis.call('ZREMRANGEBYSCORE', key, '-inf', cutoff)
local count = redis.call('ZCARD', key)

if count >= limit then
    local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
    local retry_ms = window
    if #oldest >= 2 then
        retry_ms = math.max(1000, window - (now - tonumber(oldest[2])))
    end
    redis.call('PEXPIRE', key, window)
    return {0, math.ceil(retry_ms / 1000)}
end

redis.call('ZADD', key, now, member)
redis.call('PEXPIRE', key, window)
return {1, 0}
"""


class SlidingWindowRateLimiter:
    """Thread/async-safe in-memory sliding-window rate limiter with stale-key eviction."""

    def __init__(self, max_requests: int = 30, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._checks_since_evict = 0

    def _evict_stale(self, cutoff: float) -> None:
        stale_keys = [k for k, bucket in self._hits.items() if not bucket or bucket[-1] <= cutoff]
        for k in stale_keys:
            self._hits.pop(k, None)

    def check(self, key: str, now: float | None = None) -> tuple[bool, int]:
        ts = now if now is not None else time.monotonic()
        cutoff = ts - self.window_seconds
        bucket = self._hits[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

        self._checks_since_evict += 1
        if self._checks_since_evict >= 256:
            self._checks_since_evict = 0
            self._evict_stale(cutoff)

        if len(bucket) >= self.max_requests:
            retry_after = max(1, int(self.window_seconds - (ts - bucket[0])))
            return False, retry_after
        bucket.append(ts)
        return True, 0


class RedisSlidingWindowRateLimiter:
    """Distributed Redis sliding-window rate limiter with graceful local fallback."""

    def __init__(self, max_requests: int = 20, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.fallback = SlidingWindowRateLimiter(
            max_requests=max_requests, window_seconds=window_seconds
        )

    async def check(self, key: str, *, redis_client=None) -> tuple[bool, int]:
        settings = get_settings()
        client = redis_client if redis_client is not None else get_redis_client()
        now_ms = int(time.time() * 1000)
        window_ms = self.window_seconds * 1000
        redis_key = f"wp:rl:{key}"
        member = f"{now_ms}:{uuid.uuid4().hex}"
        try:
            result = await client.eval(
                _SLIDING_WINDOW_LUA,
                1,
                redis_key,
                now_ms,
                window_ms,
                self.max_requests,
                member,
            )
            allowed = bool(int(result[0]))
            retry_after = int(result[1])
            return allowed, retry_after
        except Exception as exc:
            logger.warning("Redis rate limiter unavailable (%s); using fallback mode.", exc)
            if settings.REDIS_RATE_LIMIT_FAIL_OPEN:
                return self.fallback.check(key)
            return False, 5


def _extract_client_ip(request: Request) -> str:
    """Extract client IP, trusting X-Forwarded-For only from configured proxy IPs."""
    peer_ip = request.client.host if request.client else "unknown"
    trusted = get_settings().trusted_proxy_ips_set
    if peer_ip in trusted:
        forwarded_for = request.headers.get("x-forwarded-for")
        if forwarded_for:
            return forwarded_for.split(",")[0].strip()
        real_ip = request.headers.get("x-real-ip")
        if real_ip:
            return real_ip.strip()
    return peer_ip


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Apply distributed rate limiting to sensitive authentication endpoints."""

    PROTECTED_PATHS = (
        "/api/v1/auth/login",
        "/api/v1/auth/register",
        "/api/v1/auth/forgot-password",
        "/api/v1/auth/reset-password",
        "/api/v1/auth/refresh",
    )

    def __init__(self, app, max_requests: int = 20, window_seconds: int = 60) -> None:
        super().__init__(app)
        self.limiter = RedisSlidingWindowRateLimiter(
            max_requests=max_requests, window_seconds=window_seconds
        )

    async def dispatch(self, request: Request, call_next) -> Response:
        if any(request.url.path.startswith(p) for p in self.PROTECTED_PATHS):
            client_ip = _extract_client_ip(request)
            allowed, retry_after = await self.limiter.check(f"{client_ip}:{request.url.path}")
            if not allowed:
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    headers={"Retry-After": str(retry_after)},
                    content={
                        "error": {
                            "code": "RATE_LIMIT_EXCEEDED",
                            "message": "Too many requests. Please try again later.",
                            "details": {"retry_after_seconds": retry_after},
                            "request_id": getattr(request.state, "request_id", None),
                        }
                    },
                )
        return await call_next(request)
