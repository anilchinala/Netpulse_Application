"""Create one local NetPulse user with a hidden password prompt."""

import argparse
import sys
from getpass import getpass
from pathlib import Path

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.database import SessionLocal, engine
from app.db.models import UserRow
from app.security import hash_password


def ensure_user_table(bind: Engine) -> None:
    """Create only the users table when the application has not started yet."""
    UserRow.__table__.create(bind=bind, checkfirst=True)


def create_user(session: Session, username: str, role: str, password: str) -> UserRow:
    """Add a user without replacing an existing account."""
    username = username.strip()
    if not username or len(username) > 128:
        raise ValueError("Username must contain 1 to 128 characters")
    if role not in {"admin", "viewer"}:
        raise ValueError("Role must be admin or viewer")
    if len(password) < 12:
        raise ValueError("Password must be at least 12 characters")
    if session.scalar(select(UserRow.id).where(UserRow.username == username)) is not None:
        raise ValueError(f"User {username} already exists; existing account was not changed")

    user = UserRow(
        username=username,
        hashed_password=hash_password(password),
        role=role,
        is_active=True,
    )
    session.add(user)
    session.flush()
    return user


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("username")
    parser.add_argument("--role", required=True, choices=("admin", "viewer"))
    args = parser.parse_args()

    ensure_user_table(engine)
    with SessionLocal() as session:
        if session.scalar(select(UserRow.id).where(UserRow.username == args.username.strip())) is not None:
            raise SystemExit(f"User {args.username} already exists; no changes made")

    password = getpass(f"Choose a NEW password for {args.username} (minimum 12 characters): ")
    confirmation = getpass("Confirm password: ")
    if password != confirmation:
        raise SystemExit("Passwords did not match; no changes made")

    try:
        with SessionLocal.begin() as session:
            create_user(session, args.username, args.role, password)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    print(f"Created active {args.role} account: {args.username}")


if __name__ == "__main__":
    main()
