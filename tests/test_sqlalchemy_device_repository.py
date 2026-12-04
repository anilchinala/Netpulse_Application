"""Integration tests for SQLite persistence, transactions, and seeding behavior."""

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.auth import get_current_user
from app.db import database
from app.db.database import Base, get_session
from app.db.models import AlertRow, DeviceRow, UserRow, migrate_legacy_device_ids
from app.main import app
from app.models import DeviceCreate
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository
from app.schemas import LoginRequest, TokenResponse, UserResponse
from app.services.device_service import (
    DeviceAlreadyExistsError,
    DeviceNotFoundError,
    DeviceService,
)
from scripts.seed_devices import DEMO_DEVICES, seed_devices


@pytest.fixture
def session_factory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[sessionmaker[Session]]:
    """Create an isolated SQLite database and session factory for each test."""
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(database, "SessionLocal", factory)
    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        lambda: UserRow(username="test-admin", role="admin", hashed_password="unused"),
    )
    yield factory
    engine.dispose()


@pytest.fixture
def device() -> DeviceCreate:
    """Create a valid base device for persistence tests."""
    return DeviceCreate(
        device_id="RT_101",
        name="Branch Router",
        device_type="router",
        ip_address="192.168.10.1",
    )


def test_user_model_and_safe_schemas(session_factory: sessionmaker[Session]) -> None:
    with session_factory() as session:
        user = UserRow(
            username="operator", hashed_password="example-hash", role="viewer"
        )
        session.add(user)
        session.commit()
        session.expire_all()
        assert user.is_active is True
        assert user.created_at.utcoffset().total_seconds() == 0
        response = UserResponse.model_validate(user).model_dump()
        assert response["username"] == "operator"
        assert "hashed_password" not in response
        assert "password" not in response
        assert "example-hash" not in UserResponse.model_validate(user).model_dump_json()
        assert "example-password" not in repr(
            LoginRequest(username="operator", password="example-password")
        )
        assert TokenResponse(access_token="example-token").token_type == "bearer"

        session.add(
            UserRow(username="operator", hashed_password="other-hash", role="admin")
        )
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()

        session.add(
            UserRow(username="other", hashed_password="other-hash", role="invalid")
        )
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()
        assert session.query(UserRow).count() == 1


def test_user_table_creation_preserves_existing_data(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'existing.db'}")
    try:
        Base.metadata.create_all(
            engine, tables=[DeviceRow.__table__, AlertRow.__table__]
        )
        with Session(engine) as session:
            session.add(
                DeviceRow(
                    device_id="RT_101",
                    name="Router",
                    device_type="router",
                    ip_address="192.168.10.1",
                    status="online",
                )
            )
            session.add(
                AlertRow(
                    device_id="RT_101",
                    message="existing alert",
                    timestamp=datetime(2026, 1, 1, tzinfo=UTC),
                )
            )
            session.commit()
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            assert session.query(DeviceRow).one().name == "Router"
            assert session.query(AlertRow).one().message == "existing alert"
            assert session.query(UserRow).count() == 0
    finally:
        engine.dispose()


def test_device_analytics_queries(
    session_factory: sessionmaker[Session], device: DeviceCreate
) -> None:
    with session_factory() as session:
        repository = SQLAlchemyDeviceRepository(session)
        empty = repository.get_device_analytics()
        assert empty.total_devices == empty.total_alerts == 0
        assert (
            empty.device_types
            == empty.alert_counts
            == empty.repeated_alert_devices
            == empty.latest_alerts
            == []
        )

        repository.add_device(device)
        repository.add_device(
            device.model_copy(
                update={
                    "device_id": "SW_102",
                    "device_type": "switch",
                    "ip_address": "192.168.10.2",
                    "status": "offline",
                }
            )
        )
        timestamp = datetime(2026, 1, 1, tzinfo=UTC)
        session.add_all(
            [
                AlertRow(
                    device_id=device.device_id, message="first", timestamp=timestamp
                ),
                AlertRow(
                    device_id=device.device_id, message="second", timestamp=timestamp
                ),
                AlertRow(
                    device_id=device.device_id,
                    message="older",
                    timestamp=datetime(2025, 1, 1, tzinfo=UTC),
                ),
                AlertRow(device_id="missing", message="orphan", timestamp=timestamp),
            ]
        )
        session.flush()
        analytics = repository.get_device_analytics()
        assert (
            analytics.total_devices,
            analytics.online_count,
            analytics.offline_count,
            analytics.total_alerts,
        ) == (2, 1, 1, 4)
        assert [
            (row.device_type, row.online_count, row.offline_count)
            for row in analytics.device_types
        ] == [("router", 1, 0), ("switch", 0, 1)]
        assert [(row.device_id, row.alert_count) for row in analytics.alert_counts] == [
            ("RT_101", 3),
            ("SW_102", 0),
        ]
        assert [
            (row.device_id, row.alert_count) for row in analytics.repeated_alert_devices
        ] == [("RT_101", 3)]
        assert [(row.device_id, row.message) for row in analytics.latest_alerts] == [
            ("RT_101", "second")
        ]


def test_device_analytics_endpoint(
    session_factory: sessionmaker[Session], device: DeviceCreate
) -> None:
    client = TestClient(app)
    empty = client.get("/analytics/devices", headers={"X-Request-ID": "analytics-test"})
    assert empty.status_code == 200
    assert empty.headers["X-Request-ID"] == "analytics-test"
    assert empty.json() == {
        "total_devices": 0,
        "online_count": 0,
        "offline_count": 0,
        "device_types": [],
        "total_alerts": 0,
        "alert_counts": [],
        "repeated_alert_devices": [],
        "latest_alerts": [],
    }
    with session_factory() as session:
        SQLAlchemyDeviceRepository(session).add_device(device)
        session.add(
            AlertRow(
                device_id=device.device_id,
                message="offline",
                timestamp=datetime(2026, 1, 1, tzinfo=UTC),
            )
        )
        session.commit()
    response = client.get("/analytics/devices")
    assert response.status_code == 200
    result = response.json()
    assert (
        result["total_devices"],
        result["online_count"],
        result["total_alerts"],
    ) == (1, 1, 1)
    assert result["alert_counts"] == [
        {"device_id": "RT_101", "name": "Branch Router", "alert_count": 1}
    ]
    assert result["repeated_alert_devices"] == []
    assert result["latest_alerts"][0]["message"] == "offline"
    with session_factory() as session:
        assert session.query(DeviceRow).count() == 1
        assert session.query(AlertRow).count() == 1


def test_persistence_summary_and_alerts(
    session_factory: sessionmaker[Session], device: DeviceCreate
) -> None:
    """Verify device data, summaries, and alerts survive committed sessions."""
    with contextmanager(get_session)() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        service.register_device(device)
        service.register_device(
            device.model_copy(
                update={
                    "device_id": "SW_102",
                    "device_type": "switch",
                    "ip_address": "192.168.10.2",
                }
            )
        )
        assert service.get_device_summary().device_types == ["router", "switch"]
        service.update_status(device.device_id, "offline")
        service.update_status(device.device_id, "offline")

    with session_factory() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        assert service.get_device(device.device_id).status == "offline"
        assert service.get_device_summary().model_dump() == {
            "total_devices": 2,
            "online_count": 1,
            "offline_count": 1,
            "device_types": ["router", "switch"],
        }
        alerts = service.list_alerts()
        assert len(alerts) == 1 and alerts[0].device_id == device.device_id
        assert alerts[0].timestamp.utcoffset().total_seconds() == 0


def test_legacy_device_id_migration(session_factory: sessionmaker[Session]) -> None:
    """Verify startup migration converts legacy IDs and updates matching alerts."""
    with session_factory() as session:
        session.add(
            DeviceRow(
                device_id="RTR-101",
                name="Legacy Router",
                device_type="router",
                ip_address="192.168.10.101",
                status="online",
            )
        )
        session.add(
            DeviceRow(
                device_id="SW-102",
                name="Legacy Switch",
                device_type="switch",
                ip_address="192.168.10.102",
                status="online",
            )
        )
        session.add(
            DeviceRow(
                device_id="DEMO-HASH",
                name="Demo Server",
                device_type="server",
                ip_address="172.16.10.103",
                status="online",
            )
        )
        session.add(
            AlertRow(
                device_id="RTR-101",
                message="Device RTR-101 went offline",
                timestamp=__import__("datetime").datetime.now(
                    __import__("datetime").timezone.utc
                ),
            )
        )
        session.commit()

        assert migrate_legacy_device_ids(session) == 3

        assert session.get(DeviceRow, "RT_101") is not None
        assert session.get(DeviceRow, "SW_102") is not None
        assert session.get(DeviceRow, "SRV_001") is not None
        alert = session.query(AlertRow).one()
        assert alert.device_id == "RT_101"
        assert "RT_101" in alert.message


def test_duplicate_and_missing_errors(
    session_factory: sessionmaker[Session], device: DeviceCreate
) -> None:
    """Verify SQL-backed duplicate and missing-device domain errors."""
    with contextmanager(get_session)() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        service.register_device(device)
        with pytest.raises(DeviceAlreadyExistsError):
            service.register_device(device)
        with pytest.raises(DeviceNotFoundError):
            service.get_device("missing")
        with pytest.raises(DeviceNotFoundError):
            service.update_status("missing", "offline")


def test_database_rejects_duplicate_ip_addresses(
    session_factory: sessionmaker[Session],
) -> None:
    """Verify the database unique index blocks duplicate IPs below the service layer."""
    with session_factory() as session:
        session.add(
            DeviceRow(
                device_id="RT_201",
                name="First Router",
                device_type="router",
                ip_address="192.168.20.1",
                status="online",
            )
        )
        session.commit()

        session.add(
            DeviceRow(
                device_id="RT_202",
                name="Second Router",
                device_type="router",
                ip_address="192.168.20.1",
                status="online",
            )
        )
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()


def test_initial_offline_registration_has_no_alert(
    session_factory: sessionmaker[Session], device: DeviceCreate
) -> None:
    """Verify a newly registered offline device does not create an alert."""
    with contextmanager(get_session)() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        service.register_device(device.model_copy(update={"status": "offline"}))
        assert service.list_alerts() == []

    with session_factory() as session:
        assert DeviceService(SQLAlchemyDeviceRepository(session)).list_alerts() == []


def test_rollback_status_and_alert(
    session_factory: sessionmaker[Session], device: DeviceCreate
) -> None:
    """Verify status and alert changes roll back together after a failure."""
    with contextmanager(get_session)() as session:
        DeviceService(SQLAlchemyDeviceRepository(session)).register_device(device)

    with (
        pytest.raises(RuntimeError, match="injected failure"),
        contextmanager(get_session)() as session,
    ):
        DeviceService(SQLAlchemyDeviceRepository(session)).update_status(
            device.device_id, "offline"
        )
        session.flush()
        raise RuntimeError("injected failure")

    with session_factory() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        assert service.get_device(device.device_id).status == "online"
        assert service.list_alerts() == []


def test_commit_failure_does_not_send_success(
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    device: DeviceCreate,
) -> None:
    """Verify commit failures prevent a successful API response and persist no device."""

    class FailingSession(Session):
        """Session subclass that injects a commit failure for transaction testing."""

        def commit(self) -> None:
            """Flush staged work and raise the injected commit error."""
            self.flush()
            raise RuntimeError("injected commit failure")

    monkeypatch.setattr(
        database,
        "SessionLocal",
        sessionmaker(bind=session_factory.kw["bind"], class_=FailingSession),
    )
    body = device.model_dump_json().encode()
    messages = []

    async def receive():
        """Provide the ASGI request body to the FastAPI application."""
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message):
        """Capture ASGI response messages for status assertions."""
        messages.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/devices",
        "raw_path": b"/devices",
        "query_string": b"",
        "headers": [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
        ],
        "server": ("testserver", 80),
        "client": ("testclient", 1234),
        "root_path": "",
    }
    with pytest.raises(RuntimeError, match="injected commit failure"):
        asyncio.run(app(scope, receive, send))

    assert (
        next(
            message["status"]
            for message in messages
            if message["type"] == "http.response.start"
        )
        == 500
    )
    with session_factory() as session:
        assert DeviceService(SQLAlchemyDeviceRepository(session)).list_devices() == []


def test_seed_is_idempotent_and_preserves_existing_devices(
    session_factory: sessionmaker[Session], device: DeviceCreate
) -> None:
    """Verify repeated seeding adds 15 demo devices once and preserves existing data."""
    with contextmanager(get_session)() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        service.register_device(device)
        assert seed_devices(service) == (15, 0)
        assert seed_devices(service) == (0, 15)

    with session_factory() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        devices = service.list_devices()
        assert len(devices) == 16
        assert service.get_device(device.device_id).model_dump() == device.model_dump()
        assert {
            (item.name, item.device_type, str(item.ip_address), item.status)
            for item in devices
            if item.device_id != device.device_id
        } == set(DEMO_DEVICES)
        assert service.list_alerts() == []


def test_seed_skips_existing_names_or_addresses(
    session_factory: sessionmaker[Session], device: DeviceCreate
) -> None:
    """Verify seeding skips colliding names or IP addresses."""
    original = device.model_copy(
        update={"name": "Existing router", "ip_address": "192.168.60.11"}
    )
    with contextmanager(get_session)() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        service.register_device(original)
        assert seed_devices(service) == (14, 1)
        assert seed_devices(service) == (0, 15)
        assert service.get_device(original.device_id).name == "Existing router"


def test_seed_preserves_unrelated_device_with_colliding_id(
    session_factory: sessionmaker[Session], device: DeviceCreate
) -> None:
    """Verify existing data remains unchanged when a generated demo ID collides."""
    colliding_id = "RT_001"
    original = device.model_copy(update={"device_id": colliding_id})
    with contextmanager(get_session)() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        service.register_device(original)
        assert seed_devices(service) == (15, 0)
        assert seed_devices(service) == (0, 15)
        assert service.get_device(colliding_id).name == original.name
        assert len(service.list_devices()) == 16
