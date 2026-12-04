"""Local authentication and browser-origin configuration."""

import os
import secrets
import tempfile
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_MINUTES = 30
SECRET_FILE = Path(__file__).resolve().parent.parent / ".jwt_secret"


def get_jwt_secret() -> str:
    """Use a configured key or create a private persistent local key."""
    configured = os.environ.get("JWT_SECRET_KEY", "")
    if configured:
        if len(configured.encode()) < 32:
            raise ValueError("JWT_SECRET_KEY must contain at least 32 bytes")
        return configured
    if not SECRET_FILE.exists():
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".jwt_secret.", dir=SECRET_FILE.parent
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as temporary:
                temporary.write(secrets.token_urlsafe(48))
            try:
                os.link(temporary_name, SECRET_FILE)
            except FileExistsError:
                pass
        finally:
            os.unlink(temporary_name)
    secret = SECRET_FILE.read_text(encoding="utf-8").strip()
    if len(secret.encode()) < 32:
        raise ValueError(
            "Local JWT secret is invalid; configure a secure JWT_SECRET_KEY"
        )
    return secret


def cors_origins() -> list[str]:
    """Return explicitly configured frontend origins."""
    configured = os.getenv(
        "NETPULSE_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    )
    return [origin.strip() for origin in configured.split(",") if origin.strip()]
