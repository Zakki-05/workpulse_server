import time
from collections import defaultdict, deque

from fastapi import status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response


class SlidingWindowRateLimiter:
    """Thread/async-safe in-memory sliding-window rate limiter keyed by client IP & path."""

    def __init__(self, max_requests: int = 30, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, now: float | None = None) -> tuple[bool, int]:
        ts = now if now is not None else time.monotonic()
        cutoff = ts - self.window_seconds
        bucket = self._hits[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            retry_after = max(1, int(self.window_seconds - (ts - bucket[0])))
            return False, retry_after
        bucket.append(ts)
        return True, 0


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Apply strict rate limiting to authentication endpoints."""

    PROTECTED_PATHS = (
        "/api/v1/auth/login",
        "/api/v1/auth/register",
        "/api/v1/auth/forgot-password",
    )

    def __init__(self, app, max_requests: int = 20, window_seconds: int = 60) -> None:
        super().__init__(app)
        self.limiter = SlidingWindowRateLimiter(
            max_requests=max_requests, window_seconds=window_seconds
        )

    async def dispatch(self, request: Request, call_next) -> Response:
        if any(request.url.path.startswith(p) for p in self.PROTECTED_PATHS):
            client_ip = request.client.host if request.client else "unknown"
            allowed, retry_after = self.limiter.check(f"{client_ip}:{request.url.path}")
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
