"""Argon2 password verification and short-lived signed access tokens."""

from datetime import UTC, datetime, timedelta

import jwt
from argon2.exceptions import InvalidHashError, VerificationError
from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError

from app.config import ACCESS_TOKEN_MINUTES, JWT_ALGORITHM, get_jwt_secret

password_hash = PasswordHash.recommended()
DUMMY_PASSWORD_HASH = password_hash.hash("netpulse-dummy-password")


def hash_password(password: str) -> str:
    """Hash a password with Argon2."""
    return password_hash.hash(password)


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password without exposing malformed stored hashes."""
    try:
        return password_hash.verify(password, stored_hash)
    except (
        UnknownHashError,
        InvalidHashError,
        VerificationError,
        ValueError,
        TypeError,
    ):
        return False


def create_access_token(subject: str, expires_delta: timedelta | None = None) -> str:
    """Sign a token for a user ID with an issued-at time and expiry."""
    now = datetime.now(UTC)
    expiration = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=ACCESS_TOKEN_MINUTES)
    )
    return jwt.encode(
        {"sub": subject, "iat": now, "exp": expiration},
        get_jwt_secret(),
        algorithm=JWT_ALGORITHM,
    )


def decode_access_token(token: str) -> str:
    """Validate token signature, algorithm, required claims, and expiry."""
    payload = jwt.decode(
        token,
        get_jwt_secret(),
        algorithms=[JWT_ALGORITHM],
        options={"require": ["sub", "iat", "exp"]},
    )
    subject = payload["sub"]
    if not isinstance(subject, str) or not subject:
        raise jwt.InvalidTokenError("Invalid subject")
    return subject
