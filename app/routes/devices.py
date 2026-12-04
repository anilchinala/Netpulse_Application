"""FastAPI routes that expose the NetPulse device and alert operations."""

from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_admin
from app.db.database import get_session
from app.db.dependencies import get_device_service
from app.logging_config import safe_device_id
from app.models import (
    AlertResponse,
    DeviceAnalytics,
    DeviceCreate,
    DeviceResponse,
    DeviceStatus,
    DeviceSummary,
    DeviceType,
    ProbeResponse,
    StatusUpdate,
)
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository
from app.services.device_service import DeviceService
from app.services.probe import simulate_device_probe

DEVICE_ID_PATTERN = r"^(?:RT|SW|SRV)_\d{3}$"


def require_json_body(request: Request) -> None:
    """Reject unsupported media types after authentication and authorization."""
    content_type = (
        request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    )
    if content_type != "application/json" and not content_type.endswith("+json"):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Content-Type must be application/json",
        )


router = APIRouter(dependencies=[Depends(get_current_user)])
ServiceDependency = Annotated[DeviceService, Depends(get_device_service)]
logger = structlog.get_logger("netpulse.routes")


def verify_probe_device(
    device_id: Annotated[str, Path(pattern=DEVICE_ID_PATTERN)],
    service: ServiceDependency,
) -> str:
    """Verify that a device exists before running a simulated probe."""
    service.get_device(device_id)
    return device_id


@router.post(
    "/devices",
    response_model=DeviceResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "Device already exists"}},
    dependencies=[Depends(require_admin), Depends(require_json_body)],
)
def register_device(device: DeviceCreate, service: ServiceDependency) -> DeviceResponse:
    """Register a new device through the application service."""
    logger.info(
        "device_registration_requested", device_id=safe_device_id(device.device_id)
    )
    return service.register_device(device)


@router.get("/devices", response_model=list[DeviceResponse])
def list_devices(
    service: ServiceDependency,
    status: DeviceStatus | None = None,
    device_type: DeviceType | None = None,
    search: Annotated[
        str | None, Query(min_length=1, max_length=100, pattern=r".*\S.*")
    ] = None,
    limit: Annotated[int | None, Query(ge=1, le=100)] = None,
    offset: Annotated[int | None, Query(ge=0)] = None,
) -> list[DeviceResponse]:
    """List devices using optional status, type, search, and pagination filters."""
    return service.list_devices(
        status=status,
        device_type=device_type,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.get("/devices/summary", response_model=DeviceSummary)
def get_device_summary(service: ServiceDependency) -> DeviceSummary:
    """Return aggregate device counts and available device types."""
    return service.get_device_summary()


@router.get("/analytics/devices", response_model=DeviceAnalytics)
def get_device_analytics(
    session: Annotated[Session, Depends(get_session, scope="function")],
) -> DeviceAnalytics:
    """Return read-only SQL analytics for devices and alerts."""
    return SQLAlchemyDeviceRepository(session).get_device_analytics()


@router.get(
    "/devices/{device_id}",
    response_model=DeviceResponse,
    responses={404: {"description": "Device not found"}},
)
def get_device(
    device_id: Annotated[str, Path(pattern=DEVICE_ID_PATTERN)],
    service: ServiceDependency,
) -> DeviceResponse:
    """Fetch one device by its application-specific device ID."""
    return service.get_device(device_id)


@router.patch(
    "/devices/{device_id}/status",
    response_model=DeviceResponse,
    responses={404: {"description": "Device not found"}},
    dependencies=[Depends(require_admin), Depends(require_json_body)],
)
def update_status(
    device_id: Annotated[str, Path(pattern=DEVICE_ID_PATTERN)],
    update: StatusUpdate,
    service: ServiceDependency,
) -> DeviceResponse:
    """Update a device status and trigger state-change behavior."""
    return service.update_status(device_id, update.status)


@router.get(
    "/devices/{device_id}/probe",
    response_model=ProbeResponse,
    responses={404: {"description": "Device not found"}},
)
async def probe_device(
    device_id: Annotated[str, Depends(verify_probe_device)],
) -> dict[str, str | bool]:
    """Run a non-network simulated probe for an existing device."""
    return await simulate_device_probe(device_id)


@router.get("/alerts", response_model=list[AlertResponse])
def list_alerts(service: ServiceDependency) -> list[AlertResponse]:
    """Return all alerts stored by the application."""
    return service.list_alerts()
