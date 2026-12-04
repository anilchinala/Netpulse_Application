"""Unit tests for DeviceService business rules using an in-memory repository."""

import asyncio

import pytest

from app.models import DeviceCreate
from app.repositories.device_repository import InMemoryDeviceRepository
from app.services.device_service import (
    DeviceAlreadyExistsError,
    DeviceNotFoundError,
    DeviceService,
    DuplicateIPAddressError,
)
from app.services.probe import simulate_device_probe


@pytest.fixture
def service() -> DeviceService:
    """Create a service backed by isolated in-memory storage."""
    return DeviceService(InMemoryDeviceRepository())


@pytest.fixture
def device() -> DeviceCreate:
    """Create a valid default device for service tests."""
    return DeviceCreate(
        device_id="RT_101",
        name="Branch Router",
        device_type="router",
        ip_address="192.168.10.1",
    )


def test_registration_and_retrieval(
    service: DeviceService, device: DeviceCreate
) -> None:
    """Verify registration, retrieval, and inventory listing."""
    assert service.register_device(device).device_id == device.device_id
    assert service.get_device(device.device_id).model_dump() == device.model_dump()
    assert len(service.list_devices()) == 1


def test_duplicate_device(service: DeviceService, device: DeviceCreate) -> None:
    """Verify that registering the same ID twice raises a domain error."""
    service.register_device(device)
    with pytest.raises(DeviceAlreadyExistsError):
        service.register_device(device)


def test_duplicate_ip_address(service: DeviceService, device: DeviceCreate) -> None:
    """Verify that a second device cannot reuse an existing IP address."""
    service.register_device(device)
    duplicate_ip = device.model_copy(
        update={"device_id": "RT_102", "name": "Second Router"}
    )
    with pytest.raises(DuplicateIPAddressError):
        service.register_device(duplicate_ip)


def test_missing_device(service: DeviceService) -> None:
    """Verify missing-device errors for lookup and status operations."""
    with pytest.raises(DeviceNotFoundError):
        service.get_device("missing")
    with pytest.raises(DeviceNotFoundError):
        service.update_status("missing", "offline")


def test_initial_offline_does_not_alert(
    service: DeviceService, device: DeviceCreate
) -> None:
    """Verify registration as offline does not create a transition alert."""
    service.register_device(device.model_copy(update={"status": "offline"}))
    assert service.list_alerts() == []


def test_offline_transition_alerts_once(
    service: DeviceService, device: DeviceCreate
) -> None:
    """Verify only the online-to-offline transition creates one alert."""
    service.register_device(device)
    assert service.update_status(device.device_id, "offline").status == "offline"
    service.update_status(device.device_id, "offline")
    alerts = service.list_alerts()
    assert len(alerts) == 1
    assert alerts[0].device_id == device.device_id
    assert alerts[0].timestamp.utcoffset().total_seconds() == 0


def test_empty_summary(service: DeviceService) -> None:
    """Verify summary values when the inventory is empty."""
    assert service.get_device_summary().model_dump() == {
        "total_devices": 0,
        "online_count": 0,
        "offline_count": 0,
        "device_types": [],
    }


def test_populated_summary(service: DeviceService, device: DeviceCreate) -> None:
    """Verify status counts and sorted types in a populated inventory."""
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
    service.register_device(
        device.model_copy(update={"device_id": "RT_103", "ip_address": "192.168.10.3"})
    )
    service.update_status(device.device_id, "offline")
    assert service.get_device_summary().model_dump() == {
        "total_devices": 3,
        "online_count": 2,
        "offline_count": 1,
        "device_types": ["router", "switch"],
    }


def test_simulated_probe() -> None:
    """Verify the deterministic shape of a simulated probe result."""
    assert asyncio.run(simulate_device_probe("RT_101")) == {
        "device_id": "RT_101",
        "reachable": True,
        "simulated": True,
    }
