from datetime import UTC, datetime, timedelta
import uuid

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import HTTPException, status

from app.config import get_settings


JWT_ALGORITHM = "HS256"
_password_hasher = PasswordHasher()
_DUMMY_PASSWORD_HASH = _password_hasher.hash(
    "companyos-login-timing-placeholder-not-a-real-credential"
)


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


def verify_login_password(password: str, password_hash: str | None) -> bool:
    """Verify login credentials without a cheap unknown-account code path.

    An Argon2 verification is performed even when no account exists. This does
    not replace request throttling, but it avoids making account discovery as
    simple as comparing an expensive known-user request with a cheap miss.
    """
    candidate_hash = password_hash or _DUMMY_PASSWORD_HASH
    return verify_password(password, candidate_hash) and password_hash is not None


def create_access_token(user_id: uuid.UUID, auth_version: int = 0) -> str:
    now = datetime.now(UTC)
    expires_in = access_token_expiry_seconds()
    return jwt.encode(
        {
            "sub": str(user_id),
            "ver": auth_version,
            "iat": now,
            "exp": now + timedelta(seconds=expires_in),
        },
        _signing_secret(),
        algorithm=JWT_ALGORITHM,
    )


def decode_access_token(token: str) -> tuple[uuid.UUID, int]:
    claims = jwt.decode(
        token,
        _signing_secret(),
        algorithms=[JWT_ALGORITHM],
        options={"require": ["sub", "iat", "exp"]},
    )
    try:
        subject = uuid.UUID(claims["sub"])
        auth_version = claims["ver"]
        if isinstance(auth_version, bool) or not isinstance(auth_version, int) or auth_version < 0:
            raise ValueError("Invalid token version.")
        return subject, auth_version
    except (KeyError, TypeError, ValueError) as error:
        raise jwt.InvalidTokenError("Invalid token subject.") from error
