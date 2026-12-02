from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, status

from app.db.dependencies import get_device_service
from app.logging_config import safe_device_id
from app.models import AlertResponse, DeviceCreate, DeviceResponse, DeviceSummary, ProbeResponse, StatusUpdate
from app.services.device_service import DeviceService
from app.services.probe import simulate_device_probe

router = APIRouter()
ServiceDependency = Annotated[DeviceService, Depends(get_device_service)]
logger = structlog.get_logger("netpulse.routes")


def verify_probe_device(device_id: str, service: ServiceDependency) -> str:
    service.get_device(device_id)
    return device_id


@router.post("/devices", response_model=DeviceResponse, status_code=status.HTTP_201_CREATED,
             responses={409: {"description": "Device already exists"}})
def register_device(device: DeviceCreate, service: ServiceDependency) -> DeviceResponse:
    logger.info("device_registration_requested", device_id=safe_device_id(device.device_id))
    return service.register_device(device)


@router.get("/devices", response_model=list[DeviceResponse])
def list_devices(service: ServiceDependency) -> list[DeviceResponse]:
    return service.list_devices()


@router.get("/devices/summary", response_model=DeviceSummary)
def get_device_summary(service: ServiceDependency) -> DeviceSummary:
    return service.get_device_summary()


@router.get("/devices/{device_id}", response_model=DeviceResponse,
            responses={404: {"description": "Device not found"}})
def get_device(device_id: str, service: ServiceDependency) -> DeviceResponse:
    return service.get_device(device_id)


@router.patch("/devices/{device_id}/status", response_model=DeviceResponse,
              responses={404: {"description": "Device not found"}})
def update_status(device_id: str, update: StatusUpdate, service: ServiceDependency) -> DeviceResponse:
    return service.update_status(device_id, update.status)


@router.get("/devices/{device_id}/probe", response_model=ProbeResponse,
            responses={404: {"description": "Device not found"}})
async def probe_device(device_id: Annotated[str, Depends(verify_probe_device)]) -> dict[str, str | bool]:
    return await simulate_device_probe(device_id)


@router.get("/alerts", response_model=list[AlertResponse])
def list_alerts(service: ServiceDependency) -> list[AlertResponse]:
    return service.list_alerts()