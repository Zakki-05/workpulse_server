from fastapi import APIRouter

api_router = APIRouter()


@api_router.get("/health", tags=["Health"])
async def health_check() -> dict[str, str]:
    """Liveness check for API v1."""
    return {"status": "ok", "service": "workpulse-api"}
