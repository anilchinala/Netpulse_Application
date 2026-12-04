"""Domain event helpers that create records for device state changes."""

from datetime import UTC, datetime

from app.models import AlertResponse
from app.repositories.contracts import DeviceRepository


def create_offline_alert(repository: DeviceRepository, device_id: str) -> None:
    """Create and save an alert for a device that transitioned offline."""
    repository.save_alert(
        AlertResponse(
            device_id=device_id,
            message=f"Device {device_id} went offline",
            timestamp=datetime.now(UTC),
        )
    )
