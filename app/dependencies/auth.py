import uuid

from fastapi import Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.core.security import decode_access_token
from app.database.session import get_db
from app.modules.auth.models import User
from app.modules.auth.repository import AuthRepository

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Authenticate request via Bearer JWT and return the active User."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppException(
            code="NOT_AUTHENTICATED",
            message="Authentication credentials were not provided.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    payload = decode_access_token(credentials.credentials)
    try:
        user_id = uuid.UUID(payload["sub"])
    except (KeyError, ValueError) as exc:
        raise AppException(
            code="INVALID_TOKEN",
            message="Malformed token subject.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc

    repo = AuthRepository(db)
    user = await repo.get_user_by_id(user_id)
    if user is None:
        raise AppException(
            code="USER_NOT_FOUND",
            message="User account not found.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    if not user.is_active:
        raise AppException(
            code="ACCOUNT_INACTIVE",
            message="User account is deactivated.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return user
