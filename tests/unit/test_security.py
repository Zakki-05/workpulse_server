import uuid
from datetime import timedelta

import pytest

from app.core.exceptions import AppException
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_password,
)


def test_argon2_password_hashing() -> None:
    hashed = hash_password("StrongPass123")
    assert hashed != "StrongPass123"
    assert hashed.startswith("$argon2")
    assert verify_password("StrongPass123", hashed) is True
    assert verify_password("WrongPass123", hashed) is False
    assert verify_password("StrongPass123", "not-a-valid-hash") is False


def test_jwt_create_and_decode() -> None:
    user_id = uuid.uuid4()
    token = create_access_token(subject=user_id, extra_claims={"is_super_admin": False})
    payload = decode_access_token(token)
    assert payload["sub"] == str(user_id)
    assert payload["type"] == "access"
    assert payload["is_super_admin"] is False


def test_jwt_expired_raises_401() -> None:
    token = create_access_token(subject=uuid.uuid4(), expires_delta=timedelta(seconds=-5))
    with pytest.raises(AppException) as exc:
        decode_access_token(token)
    assert exc.value.code == "TOKEN_EXPIRED"
    assert exc.value.status_code == 401


def test_jwt_invalid_raises_401() -> None:
    with pytest.raises(AppException) as exc:
        decode_access_token("invalid.jwt.token")
    assert exc.value.code == "INVALID_TOKEN"
    assert exc.value.status_code == 401


def test_opaque_token_and_hash() -> None:
    t1 = generate_opaque_token(32)
    t2 = generate_opaque_token(32)
    assert t1 != t2
    assert len(hash_token(t1)) == 64
    assert hash_token(t1) == hash_token(t1)
