"""Authentication request and response schemas."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints


class LoginRequest(BaseModel):
    """Credentials accepted by the login endpoint."""

    username: str = Field(min_length=1, max_length=128)
    password: SecretStr = Field(min_length=1, max_length=1024)


class CreateUserRequest(BaseModel):
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
    password: SecretStr = Field(min_length=12, max_length=1024)
    role: Literal["admin", "viewer"]


class UserResponse(BaseModel):
    """Public user details, excluding password hashes."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: Literal["admin", "viewer"]
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    """Access token returned by the login endpoint."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
