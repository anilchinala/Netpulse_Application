"""Isolated tests for authentication and access control."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app import config
from app.db.database import DATABASE_PATH, Base, get_session
from app.db.models import AlertRow, DeviceRow, UserRow
from app.main import app
from app.schemas import LoginRequest, UserResponse
from app.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from scripts.create_user import create_user, ensure_user_table


def test_password_hash_and_invalid_hash() -> None:
    stored = hash_password("example-passphrase")
    assert stored != "example-passphrase"
    assert verify_password("example-passphrase", stored)
    assert not verify_password("wrong-passphrase", stored)
    assert not verify_password("example-passphrase", "invalid-hash")
    assert not verify_password("example-passphrase", "$argon2id$invalid")


def test_token_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "JWT_SECRET_KEY", "test-signing-key-with-at-least-48-bytes-for-sha384-check"
    )
    token = create_access_token("42")
    assert decode_access_token(token) == "42"
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(token + "invalid")
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(create_access_token("42", timedelta(seconds=-1)))
    missing_claims = jwt.encode(
        {"sub": "42"}, config.get_jwt_secret(), algorithm="HS256"
    )
    with pytest.raises(jwt.MissingRequiredClaimError):
        decode_access_token(missing_claims)
    wrong_algorithm = jwt.encode(
        {"sub": "42", "iat": 1, "exp": 9999999999},
        config.get_jwt_secret(),
        algorithm="HS384",
    )
    with pytest.raises(jwt.InvalidAlgorithmError):
        decode_access_token(wrong_algorithm)


def test_local_signing_key_is_persistent(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.setattr(config, "SECRET_FILE", tmp_path / "key")
    secret = config.get_jwt_secret()
    assert len(secret) >= 32
    assert config.get_jwt_secret() == secret
    assert config.SECRET_FILE.stat().st_mode & 0o077 == 0


def test_default_database_path_is_project_root() -> None:
    assert DATABASE_PATH == Path(__file__).resolve().parents[1] / "netpulse.db"


def test_user_schema_constraints_and_existing_records(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'schema.db'}")
    try:
        DeviceRow.__table__.create(engine)
        AlertRow.__table__.create(engine)
        with Session(engine) as session, session.begin():
            session.add(DeviceRow(device_id="RT_001", name="Router", device_type="router", ip_address="192.168.1.1", status="online"))
            session.add(AlertRow(device_id="RT_001", message="Example alert", timestamp=datetime.now(UTC)))
        Base.metadata.create_all(engine)
        with Session(engine) as session, session.begin():
            user = UserRow(username="example", hashed_password="stored-hash", role="viewer")
            session.add(user)
            session.flush()
            public = UserResponse.model_validate(user).model_dump()
            assert public["username"] == "example"
            assert public["created_at"].utcoffset() == timedelta(0)
            assert "hashed_password" not in public
            assert "password" not in public
            assert session.get(DeviceRow, "RT_001") is not None
            assert session.scalar(select(AlertRow.message)) == "Example alert"
        with Session(engine) as session, pytest.raises(IntegrityError):
            session.add(UserRow(username="example", hashed_password="other-hash", role="admin"))
            session.commit()
        with Session(engine) as session, pytest.raises(IntegrityError):
            session.add(UserRow(username="other", hashed_password="other-hash", role="invalid"))
            session.commit()
        assert "example-password" not in repr(LoginRequest(username="example", password="example-password"))
    finally:
        engine.dispose()


def test_create_user_hashes_password_and_never_overwrites(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'create-user.db'}")
    ensure_user_table(engine)
    assert engine.dialect.has_table(engine.connect(), "users")
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    password = "test-password-long-enough"
    try:
        with factory.begin() as session:
            user = create_user(session, "cult_12", "admin", password)
            user_id = user.id
            stored_hash = user.hashed_password
        assert stored_hash != password
        assert verify_password(password, stored_hash)
        with factory.begin() as session, pytest.raises(
            ValueError, match="already exists"
        ):
            create_user(session, "cult_12", "viewer", "different-long-password")
        with factory() as session:
            user = session.get(UserRow, user_id)
            assert user.username == "cult_12"
            assert user.role == "admin"
            assert user.hashed_password == stored_hash
            with pytest.raises(ValueError, match="at least 12"):
                create_user(session, "short-pass", "viewer", "short")
    finally:
        engine.dispose()


@pytest.fixture
def auth_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[TestClient, sessionmaker[Session]]]:
    monkeypatch.setenv("JWT_SECRET_KEY", "test-signing-key-with-at-least-32-bytes")
    monkeypatch.setattr("app.main.create_tables", lambda: None)
    engine = create_engine(
        f"sqlite:///{tmp_path / 'auth.db'}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory.begin() as session:
        hashed = hash_password("test-password")
        session.add_all(
            [
                UserRow(username="cult_12", hashed_password=hashed, role="admin"),
                UserRow(username="admin", hashed_password=hashed, role="admin"),
                UserRow(username="viewer", hashed_password=hashed, role="viewer"),
                UserRow(
                    username="inactive",
                    hashed_password=hashed,
                    role="viewer",
                    is_active=False,
                ),
                DeviceRow(
                    device_id="RT_101",
                    name="Router",
                    device_type="router",
                    ip_address="192.168.10.1",
                    status="online",
                ),
            ]
        )

    def override_session():
        with factory() as session:
            try:
                yield session
                session.commit()
            except BaseException:
                session.rollback()
                raise

    monkeypatch.setitem(app.dependency_overrides, get_session, override_session)
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client, factory
    finally:
        engine.dispose()


def login_headers(client: TestClient, username: str) -> dict[str, str]:
    response = client.post(
        "/auth/login", json={"username": username, "password": "test-password"}
    )
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_only_cult_admin_can_create_accounts(auth_client) -> None:
    client, factory = auth_client
    account = {"username": " new-user ", "password": "new-password-123", "role": "viewer"}
    assert client.post("/auth/users", json=account).status_code == 401
    for username in ("admin", "viewer"):
        assert client.post("/auth/users", headers=login_headers(client, username), json=account).status_code == 403
    headers = login_headers(client, "cult_12")
    response = client.post("/auth/users", headers=headers, json=account)
    assert response.status_code == 201
    assert response.json()["username"] == "new-user"
    assert response.json()["role"] == "viewer"
    assert "hashed_password" not in response.json()
    with factory() as session:
        user = session.scalar(select(UserRow).where(UserRow.username == "new-user"))
        assert verify_password(account["password"], user.hashed_password)
    assert client.post("/auth/users", headers=headers, json=account).status_code == 409
    assert client.post("/auth/users", headers=headers, json={**account, "username": "new-admin", "role": "admin"}).status_code == 201
    assert client.post("/auth/users", headers=headers, json={**account, "role": "other"}).status_code == 422
    assert client.post("/auth/users", headers=headers, json={**account, "password": "short"}).status_code == 422
    with factory.begin() as session:
        session.scalar(select(UserRow).where(UserRow.username == "cult_12")).role = "viewer"
    assert client.post("/auth/users", headers=headers, json=account).status_code == 403


def test_login_profile_and_generic_failures(auth_client, capfd) -> None:
    client, _ = auth_client
    assert client.get("/health").status_code == 200
    assert client.get("/docs").status_code == 200
    for credentials in (
        {"username": "missing", "password": "test-password"},
        {"username": "admin", "password": "wrong-password"},
        {"username": "inactive", "password": "test-password"},
    ):
        response = client.post("/auth/login", json=credentials)
        assert response.status_code == 401
        assert response.json() == {"detail": "Invalid credentials"}
        assert response.headers["WWW-Authenticate"] == "Bearer"
    headers = login_headers(client, "admin")
    response = client.get("/auth/me", headers=headers)
    assert response.status_code == 200
    assert response.json()["username"] == "admin"
    assert response.json()["role"] == "admin"
    assert "hashed_password" not in response.json()
    assert "password" not in response.json()
    invalid = client.post(
        "/auth/login", json={"username": "admin", "password": "sensitive" * 200}
    )
    assert invalid.status_code == 422
    assert "sensitive" not in invalid.text
    output = capfd.readouterr().err
    assert "wrong-password" not in output
    assert "test-password" not in output


def test_admin_and_viewer_permissions(auth_client) -> None:
    client, _ = auth_client
    viewer = login_headers(client, "viewer")
    admin = login_headers(client, "admin")
    for path in (
        "/devices",
        "/devices/summary",
        "/devices/RT_101",
        "/devices/RT_101/probe",
        "/alerts",
        "/analytics/devices",
    ):
        assert client.get(path).status_code == 401
        assert client.get(path, headers=viewer).status_code == 200
    device = {
        "device_id": "RT_102",
        "name": "Second",
        "device_type": "router",
        "ip_address": "192.168.10.2",
    }
    assert client.post("/devices", json=device).status_code == 401
    assert client.post("/devices", headers=viewer, json=device).status_code == 403
    assert (
        client.patch(
            "/devices/RT_101/status", headers=viewer, json={"status": "offline"}
        ).status_code
        == 403
    )
    assert client.post("/devices", headers=viewer, content="bad").status_code == 403
    assert client.post("/devices", content="bad").status_code == 401
    assert (
        client.post(
            "/devices", content="{", headers={"Content-Type": "application/json"}
        ).status_code
        == 422
    )
    assert client.post("/devices", headers=admin, json=device).status_code == 201
    assert (
        client.patch(
            "/devices/RT_101/status", headers=admin, json={"status": "offline"}
        ).status_code
        == 200
    )
    assert client.get("/alerts", headers=viewer).json()[0]["device_id"] == "RT_101"


def test_token_failures_and_current_user_state(auth_client) -> None:
    client, factory = auth_client
    headers = login_headers(client, "admin")
    token = headers["Authorization"].split(" ", 1)[1]
    for bad_token in (
        "not-a-token",
        token + "bad",
        create_access_token("1", timedelta(seconds=-1)),
    ):
        response = client.get(
            "/auth/me", headers={"Authorization": f"Bearer {bad_token}"}
        )
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"
    with factory.begin() as session:
        user = session.scalar(select(UserRow).where(UserRow.username == "admin"))
        user.role = "viewer"
    assert client.post("/devices", headers=headers, json={}).status_code == 403
    with factory.begin() as session:
        user = session.scalar(select(UserRow).where(UserRow.username == "admin"))
        user.is_active = False
    assert client.get("/auth/me", headers=headers).status_code == 401
    with factory.begin() as session:
        user = session.scalar(select(UserRow).where(UserRow.username == "admin"))
        session.delete(user)
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_cors_and_security_headers(auth_client) -> None:
    client, _ = auth_client
    response = client.get("/health")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    for origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
        response = client.options(
            "/devices",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == origin
    blocked = client.options(
        "/devices",
        headers={
            "Origin": "https://untrusted.example",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert blocked.status_code == 400
    assert "access-control-allow-origin" not in blocked.headers
