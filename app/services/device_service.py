"""Business rules for registering, filtering, monitoring, and alerting devices."""

import structlog
from sqlalchemy.exc import IntegrityError

from app.events import create_offline_alert
from app.logging_config import safe_device_id
from app.models import (
    AlertResponse,
    DeviceCreate,
    DeviceResponse,
    DeviceStatus,
    DeviceSummary,
    DeviceType,
)
from app.repositories.contracts import DeviceRepository

logger = structlog.get_logger("netpulse.service")
DEFAULT_PAGE_SIZE = 20


class DeviceAlreadyExistsError(Exception):
    """Raised when registration attempts to reuse an existing device ID."""

    def __init__(self, message: str, device_id: str | None = None) -> None:
        super().__init__(message)
        self.device_id = device_id


class DuplicateIPAddressError(Exception):
    """Raised when registration attempts to reuse an existing IP address."""

    def __init__(self, message: str, ip_address: str | None = None) -> None:
        super().__init__(message)
        self.ip_address = ip_address


class DeviceNotFoundError(Exception):
    """Raised when an operation references an unknown device ID."""

    def __init__(self, message: str, device_id: str | None = None) -> None:
        super().__init__(message)
        self.device_id = device_id


class DeviceService:
    """Coordinate repository operations and NetPulse domain rules."""

    def __init__(self, repository: DeviceRepository) -> None:
        """Store the repository implementation used by this service."""
        self.repository = repository

    def register_device(self, device: DeviceCreate) -> DeviceResponse:
        """Reject duplicate IDs or IP addresses and add a new validated device."""
        if self.repository.get_device(device.device_id) is not None:
            raise DeviceAlreadyExistsError(
                f"Device {device.device_id} already exists", device.device_id
            )
        if any(
            existing.ip_address == device.ip_address
            for existing in self.repository.list_devices()
        ):
            raise DuplicateIPAddressError(
                f"IP address {device.ip_address} is already assigned to another device",
                str(device.ip_address),
            )
        try:
            registered = self.repository.add_device(device)
        except IntegrityError as error:
            if "ip_address" in str(error.orig):
                raise DuplicateIPAddressError(
                    f"IP address {device.ip_address} is already assigned to another device",
                    str(device.ip_address),
                ) from error
            raise
        logger.info("device_registered", device_id=safe_device_id(device.device_id))
        return registered

    def list_devices(
        self,
        status: DeviceStatus | None = None,
        device_type: DeviceType | None = None,
        search: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> list[DeviceResponse]:
        """Filter, sort, and paginate the device inventory."""
        devices = self.repository.list_devices()
        if status is not None:
            devices = [device for device in devices if device.status == status]
        if device_type is not None:
            devices = [
                device for device in devices if device.device_type == device_type
            ]
        if search:
            term = search.casefold()
            devices = [
                device
                for device in devices
                if any(
                    term in value.casefold()
                    for value in (
                        device.device_id,
                        device.name,
                        str(device.ip_address),
                    )
                )
            ]
        devices.sort(key=lambda device: device.device_id)
        start = offset or 0
        page_size = (
            limit
            if limit is not None
            else DEFAULT_PAGE_SIZE
            if offset is not None
            else None
        )
        return (
            devices[start : start + page_size]
            if page_size is not None
            else devices[start:]
        )

    def get_device_summary(self) -> DeviceSummary:
        """Calculate device counts and the sorted set of device types."""
        devices = self.repository.list_devices()
        counts = {"online": 0, "offline": 0}
        device_types = set()
        for device in devices:
            counts[device.status] += 1
            device_types.add(device.device_type)
        return DeviceSummary(
            total_devices=len(devices),
            online_count=counts["online"],
            offline_count=counts["offline"],
            device_types=sorted(device_types),
        )

    def get_device(self, device_id: str) -> DeviceResponse:
        """Return a device or raise a not-found domain error."""
        device = self.repository.get_device(device_id)
        if device is None:
            raise DeviceNotFoundError(f"Device {device_id} not found", device_id)
        return device

    def update_status(self, device_id: str, status: DeviceStatus) -> DeviceResponse:
        """Change status and create one alert for an online-to-offline transition."""
        previous = self.get_device(device_id)
        updated = self.repository.update_status(device_id, status)
        if previous.status != updated.status:
            logger.info(
                "device_status_changed",
                device_id=safe_device_id(device_id),
                previous_status=previous.status,
                status=updated.status,
            )
        if previous.status == "online" and updated.status == "offline":
            create_offline_alert(self.repository, device_id)
            logger.info("offline_alert_created", device_id=safe_device_id(device_id))
        return updated

    def list_alerts(self) -> list[AlertResponse]:
        """Return all device alerts from the configured repository."""
        return self.repository.list_alerts()
