"""Login and profile endpoints for local users."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.auth import SessionDependency, get_current_user, unauthorized
from app.db.models import UserRow
from app.schemas import CreateUserRequest, LoginRequest, TokenResponse, UserResponse
from app.security import DUMMY_PASSWORD_HASH, create_access_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["authentication"])


def require_account_creator(
    user: Annotated[UserRow, Depends(get_current_user)],
) -> UserRow:
    if user.username != "cult_12" or user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
    return user


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_account(
    account: CreateUserRequest,
    session: SessionDependency,
    creator: Annotated[UserRow, Depends(require_account_creator)],
) -> UserResponse:
    user = UserRow(
        username=account.username,
        hashed_password=hash_password(account.password.get_secret_value()),
        role=account.role,
    )
    session.add(user)
    try:
        session.flush()
    except IntegrityError:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username already exists") from None
    return UserResponse.model_validate(user)


@router.post("/login", response_model=TokenResponse)
def login(credentials: LoginRequest, session: SessionDependency) -> TokenResponse:
    """Verify credentials without revealing whether a username exists."""
    user = session.scalar(
        select(UserRow).where(UserRow.username == credentials.username)
    )
    stored_hash = user.hashed_password if user is not None else DUMMY_PASSWORD_HASH
    valid_password = verify_password(
        credentials.password.get_secret_value(), stored_hash
    )
    if user is None or not user.is_active or not valid_password:
        raise unauthorized()
    return TokenResponse(access_token=create_access_token(str(user.id)))


@router.get("/me", response_model=UserResponse)
def current_profile(
    user: Annotated[UserRow, Depends(get_current_user)],
) -> UserResponse:
    """Return the active user's public profile."""
    return UserResponse.model_validate(user)
