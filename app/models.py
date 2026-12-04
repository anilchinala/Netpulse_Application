"""Pydantic models that validate API requests and shape API responses."""

from datetime import datetime
from ipaddress import IPv4Address
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

DeviceType = Literal["router", "switch", "server"]
DeviceStatus = Literal["online", "offline"]

DEVICE_ID_PREFIXES = {"router": "RT", "switch": "SW", "server": "SRV"}


class DeviceCreate(BaseModel):
    """Device fields accepted when registering a network device."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "device_id": "RT_101",
                    "name": "Branch Router",
                    "device_type": "router",
                    "ip_address": "192.168.10.1",
                    "status": "online",
                }
            ]
        }
    )

    device_id: str
    name: str = Field(max_length=100)
    device_type: DeviceType
    ip_address: IPv4Address
    status: DeviceStatus = "online"

    @field_validator("device_id", "name")
    @classmethod
    def reject_blank_fields(cls, value: str, info: ValidationInfo) -> str:
        """Reject device ID or name values that contain only whitespace."""
        if not value.strip():
            raise ValueError(f"{info.field_name} must not be blank")
        return value.strip()

    @field_validator("device_id")
    @classmethod
    def normalize_device_id(cls, value: str) -> str:
        """Normalize device-ID letters to uppercase before format validation."""
        return value.upper()

    @model_validator(mode="after")
    def validate_device_id_format(self) -> "DeviceCreate":
        """Require XX_001 format and a prefix that matches the device type."""
        import re

        prefix = DEVICE_ID_PREFIXES[self.device_type]
        if not re.fullmatch(rf"{prefix}_\d{{3}}", self.device_id):
            raise ValueError(
                f"Device ID must match {prefix}_001 format for a {self.device_type} device"
            )
        return self


class DeviceResponse(DeviceCreate):
    """Complete device data returned to API consumers."""


class StatusUpdate(BaseModel):
    """Request payload used to change a device status."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"status": "offline"}]})

    status: DeviceStatus


class AlertResponse(BaseModel):
    """Alert record returned to API consumers."""

    device_id: str
    message: str
    timestamp: datetime


class DeviceSummary(BaseModel):
    """Aggregated counts and device types shown in the dashboard summary."""

    total_devices: int
    online_count: int
    offline_count: int
    device_types: list[DeviceType]


class DeviceTypeAnalytics(BaseModel):
    """Device counts for a single type, grouped by status."""

    device_type: str
    online_count: int
    offline_count: int


class DeviceAlertCount(BaseModel):
    """Alert count associated with an existing device."""

    device_id: str
    name: str
    alert_count: int


class LatestDeviceAlert(BaseModel):
    """Most recent alert for an existing device."""

    id: int
    device_id: str
    name: str
    message: str
    timestamp: datetime


class DeviceAnalytics(BaseModel):
    """Read-only aggregate analytics for devices and alerts."""

    total_devices: int
    online_count: int
    offline_count: int
    device_types: list[DeviceTypeAnalytics]
    total_alerts: int = Field(
        description="All alert rows, including unmatched device IDs."
    )
    alert_counts: list[DeviceAlertCount]
    repeated_alert_devices: list[DeviceAlertCount]
    latest_alerts: list[LatestDeviceAlert] = Field(
        description="Most recent alert per existing device, ordered newest first."
    )


class ProbeResponse(BaseModel):
    """Result returned after a simulated device reachability check."""

    device_id: str
    reachable: bool
    simulated: bool
