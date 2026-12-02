import pytest

from app.models import DeviceCreate
from app.repositories.device_repository import InMemoryDeviceRepository
from app.services.device_service import DeviceAlreadyExistsError, DeviceNotFoundError, DeviceService


@pytest.fixture
def service() -> DeviceService:
    return DeviceService(InMemoryDeviceRepository())


@pytest.fixture
def device() -> DeviceCreate:
    return DeviceCreate(device_id="RTR-101", name="Branch Router", device_type="router",
                        ip_address="192.168.10.1")


def test_registration_and_retrieval(service: DeviceService, device: DeviceCreate) -> None:
    assert service.register_device(device).device_id == device.device_id
    assert service.get_device(device.device_id).model_dump() == device.model_dump()
    assert len(service.list_devices()) == 1


def test_duplicate_device(service: DeviceService, device: DeviceCreate) -> None:
    service.register_device(device)
    with pytest.raises(DeviceAlreadyExistsError):
        service.register_device(device)


def test_missing_device(service: DeviceService) -> None:
    with pytest.raises(DeviceNotFoundError):
        service.get_device("missing")
    with pytest.raises(DeviceNotFoundError):
        service.update_status("missing", "offline")


def test_initial_offline_does_not_alert(service: DeviceService, device: DeviceCreate) -> None:
    service.register_device(device.model_copy(update={"status": "offline"}))
    assert service.list_alerts() == []


def test_offline_transition_alerts_once(service: DeviceService, device: DeviceCreate) -> None:
    service.register_device(device)
    assert service.update_status(device.device_id, "offline").status == "offline"
    service.update_status(device.device_id, "offline")
    alerts = service.list_alerts()
    assert len(alerts) == 1
    assert alerts[0].device_id == device.device_id
    assert alerts[0].timestamp.utcoffset().total_seconds() == 0