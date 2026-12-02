import json
import re
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import structlog
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.database import Base, get_session
from app.logging_config import configure_logging
from app.main import app
from app.services.device_service import DeviceService


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def override_get_session():
        session = factory()
        try:
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise
        finally:
            session.close()

    monkeypatch.setattr("app.main.create_tables", lambda: None)
    app.dependency_overrides[get_session] = override_get_session
    try:
        with TestClient(app, raise_server_exceptions=False) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_session, None)
        engine.dispose()


def json_events(capfd) -> tuple[list[dict], str]:
    output = capfd.readouterr().err
    return [json.loads(line) for line in output.splitlines() if line.startswith("{")], output


def test_rendered_logs_redact_sensitive_fields(capfd) -> None:
    configure_logging()
    configure_logging()
    structlog.get_logger("netpulse.test").info(
        "redaction_test", token="DEMO-DO-NOT-USE", Password="fake", device_id="RTR-TEST",
    )
    output = capfd.readouterr().err
    lines = output.splitlines()
    assert len(lines) == 1
    event = json.loads(lines[0])
    assert event["event"] == "redaction_test"
    assert event["level"] == "info" and event["timestamp"]
    assert event["token"] == "***" and event["Password"] == "***"
    assert event["device_id"] == "RTR-TEST" and "DEMO-DO-NOT-USE" not in output


def test_request_id_validation_and_context_cleanup(client: TestClient, capfd) -> None:
    generated = client.get("/health?token=DEMO-QUERY")
    supplied = client.get("/health", headers={"X-Request-ID": "lab-trace-101"})
    invalid = client.get("/health", headers={"X-Request-ID": "bad id DEMO-HEADER"})
    too_long = client.get("/health", headers={"X-Request-ID": "x" * 65})
    assert re.fullmatch(r"[a-f0-9]{32}", generated.headers["X-Request-ID"])
    assert supplied.headers["X-Request-ID"] == "lab-trace-101"
    assert re.fullmatch(r"[a-f0-9]{32}", invalid.headers["X-Request-ID"])
    assert re.fullmatch(r"[a-f0-9]{32}", too_long.headers["X-Request-ID"])
    events, output = json_events(capfd)
    completed = [event for event in events if event["event"] == "request_completed"]
    assert [event["request_id"] for event in completed] == [
        generated.headers["X-Request-ID"], "lab-trace-101", invalid.headers["X-Request-ID"],
        too_long.headers["X-Request-ID"],
    ]
    assert all(event["path"] == "/health" and event["status_code"] == 200 and
               event["duration_ms"] >= 0 and event["timestamp"] for event in completed)
    assert "DEMO-QUERY" not in output and "DEMO-HEADER" not in output


def test_correlated_business_events_and_domain_errors(client: TestClient, capfd) -> None:
    device = {"device_id": "RTR-TEST", "name": "Router", "device_type": "router",
              "ip_address": "192.168.10.1", "status": "online"}
    assert client.post("/devices", json=device, headers={"X-Request-ID": "register-1"}).status_code == 201
    assert client.post("/devices", json=device, headers={"X-Request-ID": "duplicate-1"}).status_code == 409
    assert client.get("/devices/unknown-404", headers={"X-Request-ID": "missing-1"}).status_code == 404
    assert client.patch("/devices/RTR-TEST/status", json={"status": "bad"}).status_code == 422
    patch = client.patch("/devices/RTR-TEST/status", json={"status": "offline"},
                         headers={"X-Request-ID": "lab-trace-401"})
    assert patch.status_code == 200 and patch.headers["X-Request-ID"] == "lab-trace-401"
    assert client.patch("/devices/RTR-TEST/status", json={"status": "offline"},
                        headers={"X-Request-ID": "repeat-1"}).status_code == 200
    alerts = client.get("/alerts").json()
    assert len(alerts) == 1 and alerts[0]["device_id"] == "RTR-TEST"
    events, output = json_events(capfd)
    registration = [event["event"] for event in events if event.get("request_id") == "register-1"]
    assert registration == ["device_registration_requested", "device_registered", "request_completed"]
    patch_events = [event for event in events if event.get("request_id") == "lab-trace-401"]
    assert [event["event"] for event in patch_events] == [
        "device_status_changed", "offline_alert_created", "request_completed",
    ]
    assert all(event["level"] == "info" and event["timestamp"] for event in patch_events)
    assert patch_events[-1]["path"] == "/devices/{device_id}/status"
    assert [event["event"] for event in events if event.get("request_id") == "repeat-1"] == ["request_completed"]
    for request_id, error_type, status in [("missing-1", "DeviceNotFoundError", 404),
                                           ("duplicate-1", "DeviceAlreadyExistsError", 409)]:
        error_events = [event for event in events if event.get("request_id") == request_id]
        warnings = [event for event in error_events if event["level"] == "warning"]
        assert len(warnings) == 1 and warnings[0]["error_type"] == error_type
        assert error_events[-1]["event"] == "request_completed" and error_events[-1]["status_code"] == status
    assert '"status": "bad"' not in output


def test_unexpected_error_is_safe_and_traced(client: TestClient, capfd, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_lookup(self, device_id):
        raise RuntimeError("DEMO-DO-NOT-LOG")

    monkeypatch.setattr(DeviceService, "get_device", fail_lookup)
    response = client.get("/devices/RTR-TEST", headers={"X-Request-ID": "failure-1"})
    assert response.status_code == 500 and response.headers["X-Request-ID"] == "failure-1"
    events, output = json_events(capfd)
    matching = [event for event in events if event.get("request_id") == "failure-1"]
    assert [event["event"] for event in matching] == ["request_failed", "request_completed"]
    assert matching[0]["level"] == "error" and matching[0]["error_type"] == "RuntimeError"
    assert matching[0]["stack_trace"] and matching[1]["status_code"] == 500
    assert "DEMO-DO-NOT-LOG" not in output and "DEMO-DO-NOT-LOG" not in response.text


def test_concurrent_requests_keep_distinct_context(client: TestClient, capfd) -> None:
    request_ids = [f"concurrent-{index}" for index in range(8)]

    def request_device(request_id: str):
        return client.get("/devices/missing", headers={"X-Request-ID": request_id})

    with ThreadPoolExecutor(max_workers=4) as executor:
        responses = list(executor.map(request_device, request_ids))
    assert all(response.status_code == 404 and response.headers["X-Request-ID"] == request_id
               for response, request_id in zip(responses, request_ids))
    events, _ = json_events(capfd)
    for request_id in request_ids:
        matching = [event for event in events if event.get("request_id") == request_id]
        assert [event["event"] for event in matching] == ["domain_error", "request_completed"]
        assert matching[0]["device_id"] == "missing"


def test_unsafe_device_id_is_not_logged(client: TestClient, capfd) -> None:
    device = {"device_id": "unsafe DEMO-DEVICE", "name": "Router", "device_type": "router",
              "ip_address": "192.168.10.1", "status": "online"}
    assert client.post("/devices", json=device).status_code == 201
    assert client.post("/devices", json=device).status_code == 409
    events, output = json_events(capfd)
    device_events = [event for event in events if "device_id" in event]
    assert device_events and all(event["device_id"] == "[redacted]" for event in device_events)
    assert "DEMO-DEVICE" not in output