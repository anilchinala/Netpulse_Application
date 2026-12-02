import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db import database
from app.db.database import Base, get_session
from app.main import app
from app.models import DeviceCreate
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository
from app.services.device_service import DeviceAlreadyExistsError, DeviceNotFoundError, DeviceService


@pytest.fixture
def session_factory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sessionmaker[Session]]:
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(database, "SessionLocal", factory)
    yield factory
    engine.dispose()


@pytest.fixture
def device() -> DeviceCreate:
    return DeviceCreate(device_id="RTR-101", name="Branch Router", device_type="router",
                        ip_address="192.168.10.1")


def test_persistence_summary_and_alerts(session_factory: sessionmaker[Session], device: DeviceCreate) -> None:
    with contextmanager(get_session)() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        service.register_device(device)
        service.register_device(device.model_copy(update={"device_id": "SW-102", "device_type": "switch"}))
        assert service.get_device_summary().device_types == ["router", "switch"]
        service.update_status(device.device_id, "offline")
        service.update_status(device.device_id, "offline")

    with session_factory() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        assert service.get_device(device.device_id).status == "offline"
        assert service.get_device_summary().model_dump() == {
            "total_devices": 2, "online_count": 1, "offline_count": 1,
            "device_types": ["router", "switch"],
        }
        alerts = service.list_alerts()
        assert len(alerts) == 1 and alerts[0].device_id == device.device_id
        assert alerts[0].timestamp.utcoffset().total_seconds() == 0


def test_duplicate_and_missing_errors(session_factory: sessionmaker[Session], device: DeviceCreate) -> None:
    with contextmanager(get_session)() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        service.register_device(device)
        with pytest.raises(DeviceAlreadyExistsError):
            service.register_device(device)
        with pytest.raises(DeviceNotFoundError):
            service.get_device("missing")
        with pytest.raises(DeviceNotFoundError):
            service.update_status("missing", "offline")


def test_initial_offline_registration_has_no_alert(session_factory: sessionmaker[Session],
                                                   device: DeviceCreate) -> None:
    with contextmanager(get_session)() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        service.register_device(device.model_copy(update={"status": "offline"}))
        assert service.list_alerts() == []

    with session_factory() as session:
        assert DeviceService(SQLAlchemyDeviceRepository(session)).list_alerts() == []


def test_rollback_status_and_alert(session_factory: sessionmaker[Session], device: DeviceCreate) -> None:
    with contextmanager(get_session)() as session:
        DeviceService(SQLAlchemyDeviceRepository(session)).register_device(device)

    with pytest.raises(RuntimeError, match="injected failure"):
        with contextmanager(get_session)() as session:
            DeviceService(SQLAlchemyDeviceRepository(session)).update_status(device.device_id, "offline")
            session.flush()
            raise RuntimeError("injected failure")

    with session_factory() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        assert service.get_device(device.device_id).status == "online"
        assert service.list_alerts() == []


def test_commit_failure_does_not_send_success(session_factory: sessionmaker[Session],
                                              monkeypatch: pytest.MonkeyPatch, device: DeviceCreate) -> None:
    class FailingSession(Session):
        def commit(self) -> None:
            self.flush()
            raise RuntimeError("injected commit failure")

    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=session_factory.kw["bind"],
                                                                 class_=FailingSession))
    body = device.model_dump_json().encode()
    messages = []

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message):
        messages.append(message)

    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
        "scheme": "http", "path": "/devices", "raw_path": b"/devices", "query_string": b"",
        "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
        "server": ("testserver", 80), "client": ("testclient", 1234), "root_path": "",
    }
    with pytest.raises(RuntimeError, match="injected commit failure"):
        asyncio.run(app(scope, receive, send))

    assert next(message["status"] for message in messages if message["type"] == "http.response.start") == 500
    with session_factory() as session:
        assert DeviceService(SQLAlchemyDeviceRepository(session)).list_devices() == []