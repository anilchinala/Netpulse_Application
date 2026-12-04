"""Repository interface shared by in-memory and SQLAlchemy implementations."""

from typing import Protocol

from app.models import AlertResponse, DeviceCreate, DeviceResponse, DeviceStatus


class DeviceRepository(Protocol):
    """Define storage operations required by DeviceService."""

    def add_device(self, device: DeviceCreate) -> DeviceResponse: ...

    def list_devices(self) -> list[DeviceResponse]: ...

    def get_device(self, device_id: str) -> DeviceResponse | None: ...

    def update_status(self, device_id: str, status: DeviceStatus) -> DeviceResponse: ...

    def save_alert(self, alert: AlertResponse) -> None: ...

    def list_alerts(self) -> list[AlertResponse]: ...
