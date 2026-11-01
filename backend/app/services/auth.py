from datetime import UTC, datetime, timedelta
import uuid

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import HTTPException, status

from app.config import get_settings


JWT_ALGORITHM = "HS256"
_password_hasher = PasswordHasher()


def _signing_secret() -> str:
    secret = get_settings().JWT_SECRET_KEY
    if secret is None or len(secret.get_secret_value().encode("utf-8")) < 32:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured.",
        )
    return secret.get_secret_value()


def ensure_auth_configured() -> None:
    _signing_secret()


def access_token_expiry_seconds() -> int:
    return get_settings().JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except VerificationError:
        return False


def create_access_token(user_id: uuid.UUID) -> str:
    now = datetime.now(UTC)
    expires_in = access_token_expiry_seconds()
    return jwt.encode(
        {
            "sub": str(user_id),
            "iat": now,
            "exp": now + timedelta(seconds=expires_in),
        },
        _signing_secret(),
        algorithm=JWT_ALGORITHM,
    )


def decode_access_token(token: str) -> uuid.UUID:
    claims = jwt.decode(
        token,
        _signing_secret(),
        algorithms=[JWT_ALGORITHM],
        options={"require": ["sub", "iat", "exp"]},
    )
    try:
        return uuid.UUID(claims["sub"])
    except (KeyError, TypeError, ValueError) as error:
        raise jwt.InvalidTokenError("Invalid token subject.") from error
