"""Request authentication and role-based authorization dependencies."""

from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.db.database import get_session
from app.db.models import UserRow
from app.security import decode_access_token

bearer = HTTPBearer(auto_error=False)
SessionDependency = Annotated[Session, Depends(get_session, scope="function")]


def unauthorized() -> HTTPException:
    """Return the same response for invalid credentials and tokens."""
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    session: SessionDependency,
) -> UserRow:
    """Validate the bearer token and load the current active user."""
    if credentials is None:
        raise unauthorized()
    try:
        subject = decode_access_token(credentials.credentials)
        if not subject.isascii() or not subject.isdecimal() or len(subject) > 18:
            raise jwt.InvalidTokenError("Invalid subject")
        user = session.get(UserRow, int(subject))
    except jwt.InvalidTokenError:
        raise unauthorized() from None
    if user is None or not user.is_active:
        raise unauthorized()
    return user


def require_admin(user: Annotated[UserRow, Depends(get_current_user)]) -> UserRow:
    """Reject authenticated users who do not currently have the admin role."""
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions"
        )
    return user
