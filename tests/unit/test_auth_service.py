import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.core.exceptions import AppException
from app.core.security import hash_password, hash_token
from app.modules.auth.models import RefreshToken, User
from app.modules.auth.schemas import LoginRequest
from app.modules.auth.service import AuthService


def _make_fake_repo() -> MagicMock:
    repo = MagicMock()
    repo.session = AsyncMock()
    repo.write_audit_log = AsyncMock()
    repo.create_refresh_token = AsyncMock()
    repo.revoke_token_family = AsyncMock()
    repo.revoke_all_user_tokens = AsyncMock()
    return repo


@pytest.mark.asyncio
async def test_login_success_and_invalid_password() -> None:
    repo = _make_fake_repo()
    user = User(
        id=uuid.uuid4(),
        email="alice@workpulse.io",
        password_hash=hash_password("SecurePass1"),
        full_name="Alice",
        is_active=True,
        is_verified=True,
        is_super_admin=False,
    )
    repo.get_user_by_email = AsyncMock(return_value=user)
    service = AuthService(repo)

    tokens = await service.login(LoginRequest(email="alice@workpulse.io", password="SecurePass1"))
    assert tokens.access_token
    assert tokens.refresh_token
    assert tokens.token_type == "bearer"
    repo.create_refresh_token.assert_awaited_once()

    with pytest.raises(AppException) as exc:
        await service.login(LoginRequest(email="alice@workpulse.io", password="WrongPassword"))
    assert exc.value.code == "INVALID_CREDENTIALS"
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_refresh_token_rotation_and_reuse_detection() -> None:
    repo = _make_fake_repo()
    user_id = uuid.uuid4()
    family_id = uuid.uuid4()
    raw_token = "raw-refresh-token-value-1234567890"
    user = User(
        id=user_id,
        email="bob@workpulse.io",
        password_hash=hash_password("SecurePass1"),
        full_name="Bob",
        is_active=True,
        is_verified=True,
        is_super_admin=False,
    )

    active_record = RefreshToken(
        id=uuid.uuid4(),
        user_id=user_id,
        token_hash=hash_token(raw_token),
        family_id=family_id,
        expires_at=datetime.now(UTC) + timedelta(days=7),
        revoked_at=None,
    )
    repo.get_refresh_token_by_hash = AsyncMock(return_value=active_record)
    repo.get_user_by_id = AsyncMock(return_value=user)

    service = AuthService(repo)
    rotated = await service.refresh(raw_token)
    assert rotated.access_token
    assert rotated.refresh_token != raw_token
    assert active_record.revoked_at is not None

    # Replay the already-revoked token -> must trigger family revocation
    with pytest.raises(AppException) as exc:
        await service.refresh(raw_token)
    assert exc.value.code == "REFRESH_TOKEN_REUSED"
    assert exc.value.status_code == 401
    repo.revoke_token_family.assert_awaited_once_with(family_id)
