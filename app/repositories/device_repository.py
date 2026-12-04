"""Simple in-memory repository for tests and demonstrations."""

from app.models import AlertResponse, DeviceCreate, DeviceResponse, DeviceStatus


class InMemoryDeviceRepository:
    """Store devices and alerts in Python collections for temporary use."""

    def __init__(self) -> None:
        """Initialize separate in-memory dictionaries and lists."""
        self._devices: dict[str, DeviceResponse] = {}
        self._alerts: list[AlertResponse] = []

    def add_device(self, device: DeviceCreate) -> DeviceResponse:
        """Convert and store a new device by its device ID."""
        stored = DeviceResponse(**device.model_dump())
        self._devices[stored.device_id] = stored.model_copy(deep=True)
        return stored.model_copy(deep=True)

    def list_devices(self) -> list[DeviceResponse]:
        """Return independent copies of all stored devices."""
        return [device.model_copy(deep=True) for device in self._devices.values()]

    def get_device(self, device_id: str) -> DeviceResponse | None:
        """Find a device by ID or return None when it does not exist."""
        device = self._devices.get(device_id)
        return device.model_copy(deep=True) if device else None

    def update_status(self, device_id: str, status: DeviceStatus) -> DeviceResponse:
        """Replace a stored device status and return an independent copy."""
        device = self._devices[device_id].model_copy(update={"status": status})
        self._devices[device_id] = device
        return device.model_copy(deep=True)

    def save_alert(self, alert: AlertResponse) -> None:
        """Append an independent copy of an alert to memory."""
        self._alerts.append(alert.model_copy(deep=True))

    def list_alerts(self) -> list[AlertResponse]:
        """Return independent copies of all stored alerts."""
        return [alert.model_copy(deep=True) for alert in self._alerts]
