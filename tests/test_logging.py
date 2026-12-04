"""Integration tests for JSON logging, request tracing, redaction, and filtering."""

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

from app.auth import get_current_user
from app.db.database import Base, get_session
from app.db.models import UserRow
from app.logging_config import configure_logging
from app.main import app
from app.services.device_service import DeviceService


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """Create a TestClient with isolated SQLite storage and session dependency."""
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def override_get_session():
        """Yield a test session and commit or roll back like the production dependency."""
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
    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        lambda: UserRow(username="test-admin", role="admin", hashed_password="unused"),
    )
    app.dependency_overrides[get_session] = override_get_session
    try:
        with TestClient(app, raise_server_exceptions=False) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_session, None)
        engine.dispose()


def json_events(capfd) -> tuple[list[dict], str]:
    """Parse JSON log lines from captured stderr and return raw output too."""
    output = capfd.readouterr().err
    return [
        json.loads(line) for line in output.splitlines() if line.startswith("{")
    ], output


def test_rendered_logs_redact_sensitive_fields(capfd) -> None:
    """Verify configured logging masks sensitive fields and does not leak values."""
    configure_logging()
    configure_logging()
    structlog.get_logger("netpulse.test").info(
        "redaction_test",
        token="DEMO-DO-NOT-USE",
        Password="fake",
        device_id="RTR-TEST",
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
    """Verify request-ID validation, response headers, and context cleanup."""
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
        generated.headers["X-Request-ID"],
        "lab-trace-101",
        invalid.headers["X-Request-ID"],
        too_long.headers["X-Request-ID"],
    ]
    assert all(
        event["path"] == "/health"
        and event["status_code"] == 200
        and event["duration_ms"] >= 0
        and event["timestamp"]
        for event in completed
    )
    assert "DEMO-QUERY" not in output and "DEMO-HEADER" not in output


def test_correlated_business_events_and_domain_errors(
    client: TestClient, capfd
) -> None:
    """Verify business events correlate with request IDs and duplicate or missing errors."""
    device = {
        "device_id": "RT_101",
        "name": "Router",
        "device_type": "router",
        "ip_address": "192.168.10.1",
        "status": "online",
    }
    assert (
        client.post(
            "/devices", json=device, headers={"X-Request-ID": "register-1"}
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/devices", json=device, headers={"X-Request-ID": "duplicate-1"}
        ).status_code
        == 409
    )
    assert (
        client.get("/devices/RT_999", headers={"X-Request-ID": "missing-1"}).status_code
        == 404
    )
    assert (
        client.patch("/devices/RT_101/status", json={"status": "bad"}).status_code
        == 422
    )
    patch = client.patch(
        "/devices/RT_101/status",
        json={"status": "offline"},
        headers={"X-Request-ID": "lab-trace-401"},
    )
    assert patch.status_code == 200 and patch.headers["X-Request-ID"] == "lab-trace-401"
    assert (
        client.patch(
            "/devices/RT_101/status",
            json={"status": "offline"},
            headers={"X-Request-ID": "repeat-1"},
        ).status_code
        == 200
    )
    alerts = client.get("/alerts").json()
    assert len(alerts) == 1 and alerts[0]["device_id"] == "RT_101"
    events, output = json_events(capfd)
    registration = [
        event["event"] for event in events if event.get("request_id") == "register-1"
    ]
    assert registration == [
        "device_registration_requested",
        "device_registered",
        "request_completed",
    ]
    patch_events = [
        event for event in events if event.get("request_id") == "lab-trace-401"
    ]
    assert [event["event"] for event in patch_events] == [
        "device_status_changed",
        "offline_alert_created",
        "request_completed",
    ]
    assert all(
        event["level"] == "info" and event["timestamp"] for event in patch_events
    )
    assert patch_events[-1]["path"] == "/devices/{device_id}/status"
    assert [
        event["event"] for event in events if event.get("request_id") == "repeat-1"
    ] == ["request_completed"]
    for request_id, error_type, status in [
        ("missing-1", "DeviceNotFoundError", 404),
        ("duplicate-1", "DeviceAlreadyExistsError", 409),
    ]:
        error_events = [
            event for event in events if event.get("request_id") == request_id
        ]
        warnings = [event for event in error_events if event["level"] == "warning"]
        assert len(warnings) == 1 and warnings[0]["error_type"] == error_type
        assert (
            error_events[-1]["event"] == "request_completed"
            and error_events[-1]["status_code"] == status
        )
    assert '"status": "bad"' not in output


def test_unexpected_error_is_safe_and_traced(
    client: TestClient, capfd, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify unexpected errors return 500 while logs remain sanitized and traced."""

    def fail_lookup(self, device_id):
        """Raise a synthetic runtime exception for the unexpected-error scenario."""
        raise RuntimeError("DEMO-DO-NOT-LOG")

    monkeypatch.setattr(DeviceService, "get_device", fail_lookup)
    response = client.get("/devices/RT_101", headers={"X-Request-ID": "failure-1"})
    assert (
        response.status_code == 500 and response.headers["X-Request-ID"] == "failure-1"
    )
    events, output = json_events(capfd)
    matching = [event for event in events if event.get("request_id") == "failure-1"]
    assert [event["event"] for event in matching] == [
        "request_failed",
        "request_completed",
    ]
    assert (
        matching[0]["level"] == "error" and matching[0]["error_type"] == "RuntimeError"
    )
    assert matching[0]["stack_trace"] and matching[1]["status_code"] == 500
    assert "DEMO-DO-NOT-LOG" not in output and "DEMO-DO-NOT-LOG" not in response.text


def test_concurrent_requests_keep_distinct_context(client: TestClient, capfd) -> None:
    """Verify concurrent requests do not mix request-ID log context."""
    request_ids = [f"concurrent-{index}" for index in range(8)]

    def request_device(request_id: str):
        """Send one missing-device request with a unique request ID."""
        return client.get("/devices/RT_999", headers={"X-Request-ID": request_id})

    with ThreadPoolExecutor(max_workers=4) as executor:
        responses = list(executor.map(request_device, request_ids))
    assert all(
        response.status_code == 404 and response.headers["X-Request-ID"] == request_id
        for response, request_id in zip(responses, request_ids)
    )
    events, _ = json_events(capfd)
    for request_id in request_ids:
        matching = [event for event in events if event.get("request_id") == request_id]
        assert [event["event"] for event in matching] == [
            "domain_error",
            "request_completed",
        ]
        assert matching[0]["device_id"] == "RT_999"


def test_invalid_device_id_format_is_rejected(client: TestClient) -> None:
    """Verify invalid and type-mismatched device IDs are rejected before logging or storage."""
    invalid_devices = [
        {"device_id": "RT101", "device_type": "router"},
        {"device_id": "SW_001", "device_type": "router"},
        {"device_id": "RT_1", "device_type": "router"},
    ]
    for device_id in invalid_devices:
        device = {
            "device_id": device_id["device_id"],
            "name": "Router",
            "device_type": device_id["device_type"],
            "ip_address": "192.168.10.1",
            "status": "online",
        }
        assert client.post("/devices", json=device).status_code == 422


def test_device_list_filters_and_pagination(client: TestClient) -> None:
    """Verify HTTP filtering, searching, sorting, limits, offsets, and validation."""
    for index in reversed(range(25)):
        device_type = "router" if index % 2 == 0 else "switch"
        prefix = "RT" if device_type == "router" else "SW"
        device = {
            "device_id": f"{prefix}_{index:03d}",
            "name": f"{'Cisco' if index % 2 == 0 else 'Office'} Device {index}",
            "device_type": "router" if index % 2 == 0 else "switch",
            "ip_address": f"192.168.10.{index + 1}",
            "status": "offline" if index % 3 == 0 else "online",
        }
        assert client.post("/devices", json=device).status_code == 201

    devices = client.get("/devices").json()
    assert len(devices) == 25
    assert [device["device_id"] for device in devices] == (
        [f"RT_{index:03d}" for index in range(25) if index % 2 == 0]
        + [f"SW_{index:03d}" for index in range(25) if index % 2 == 1]
    )
    assert all(
        device["status"] == "offline"
        for device in client.get("/devices?status=offline").json()
    )
    assert all(
        device["device_type"] == "router"
        for device in client.get("/devices?device_type=router").json()
    )
    assert len(client.get("/devices?search=cIsCo").json()) == 13
    expected_sorted = [f"RT_{index:03d}" for index in range(25) if index % 2 == 0] + [
        f"SW_{index:03d}" for index in range(25) if index % 2 == 1
    ]
    assert [
        device["device_id"] for device in client.get("/devices?limit=5&offset=5").json()
    ] == expected_sorted[5:10]
    assert len(client.get("/devices?offset=0").json()) == 20
    assert len(client.get("/devices?offset=23").json()) == 2
    assert (
        len(
            client.get("/devices?status=offline&device_type=router&search=Cisco").json()
        )
        == 5
    )
    for query in (
        "limit=0",
        "limit=101",
        "offset=-1",
        "status=unknown",
        "device_type=unknown",
    ):
        assert client.get(f"/devices?{query}").status_code == 422


def test_registration_validation_and_persistence(client: TestClient) -> None:
    """Verify registration validation, duplicate errors, and persisted retrieval."""
    device = {
        "device_id": "RT_106",
        "name": "Chennai-Edge-Router",
        "device_type": "router",
        "ip_address": "192.168.80.10",
    }
    response = client.post(
        "/devices", json=device, headers={"X-Request-ID": "register-106"}
    )
    assert (
        response.status_code == 201
        and response.headers["X-Request-ID"] == "register-106"
    )
    assert response.json() == {**device, "status": "online"}
    assert client.get("/devices/RT_106").json() == response.json()
    duplicate = client.post("/devices", json=device)
    assert (
        duplicate.status_code == 409
        and duplicate.json()["detail"] == "Device RT_106 already exists"
    )

    duplicate_ip = client.post(
        "/devices",
        json={
            **device,
            "device_id": "RT_107",
            "name": "Duplicate-IP-Router",
            "ip_address": device["ip_address"],
        },
    )
    assert duplicate_ip.status_code == 409
    assert (
        duplicate_ip.json()["detail"]
        == "IP address 192.168.80.10 is already assigned to another device"
    )

    for field, value in [
        ("device_id", ""),
        ("name", "   "),
        ("device_type", "invalid"),
        ("ip_address", "999.1.1.1"),
        ("status", "invalid"),
    ]:
        invalid = client.post("/devices", json={**device, field: value})
        assert invalid.status_code == 422, (field, invalid.json())
    assert client.get("/devices").json() == [response.json()]


def test_api_validation_rejects_invalid_inputs_before_writes(
    client: TestClient,
) -> None:
    """Verify invalid bodies, paths, queries, and media types fail safely."""
    device = {
        "device_id": "RT_108",
        "name": "Router",
        "device_type": "router",
        "ip_address": "192.168.80.11",
    }
    invalid = client.post("/devices", json={**device, "name": "x" * 101})
    assert invalid.status_code == 422
    assert invalid.json()["detail"][0]["loc"] == ["body", "name"]
    assert "input" not in invalid.json()["detail"][0]
    assert (
        client.post(
            "/devices",
            content='{"device_id":"RT_108"}',
            headers={"Content-Type": "text/plain"},
        ).status_code
        == 415
    )
    assert client.get("/devices/not-a-device-id").status_code == 422
    assert (
        client.patch(
            "/devices/not-a-device-id/status", json={"status": "offline"}
        ).status_code
        == 422
    )
    assert client.get("/devices/not-a-device-id/probe").status_code == 422
    assert client.get("/devices?search=%20%20%20").status_code == 422
    assert client.get("/devices?search=" + "x" * 101).status_code == 422
    assert client.patch("/devices/RT_108/status", json={}).status_code == 422
    assert client.get("/devices").json() == []
