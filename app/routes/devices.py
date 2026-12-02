from fastapi import APIRouter, status

from app.models import AlertResponse, DeviceCreate, DeviceResponse, DeviceSummary, ProbeResponse, StatusUpdate
from app.repositories.device_repository import InMemoryDeviceRepository
from app.services.device_service import DeviceService
from app.services.probe import simulate_device_probe

router = APIRouter()
repository = InMemoryDeviceRepository()
service = DeviceService(repository)


@router.post("/devices", response_model=DeviceResponse, status_code=status.HTTP_201_CREATED,
             responses={409: {"description": "Device already exists"}})
def register_device(device: DeviceCreate) -> DeviceResponse:
    return service.register_device(device)


@router.get("/devices", response_model=list[DeviceResponse])
def list_devices() -> list[DeviceResponse]:
    return service.list_devices()


@router.get("/devices/summary", response_model=DeviceSummary)
def get_device_summary() -> DeviceSummary:
    return service.get_device_summary()


@router.get("/devices/{device_id}", response_model=DeviceResponse,
            responses={404: {"description": "Device not found"}})
def get_device(device_id: str) -> DeviceResponse:
    return service.get_device(device_id)


@router.patch("/devices/{device_id}/status", response_model=DeviceResponse,
              responses={404: {"description": "Device not found"}})
def update_status(device_id: str, update: StatusUpdate) -> DeviceResponse:
    return service.update_status(device_id, update.status)


@router.get("/devices/{device_id}/probe", response_model=ProbeResponse,
            responses={404: {"description": "Device not found"}})
async def probe_device(device_id: str) -> dict[str, str | bool]:
    service.get_device(device_id)
    return await simulate_device_probe(device_id)


@router.get("/alerts", response_model=list[AlertResponse])
def list_alerts() -> list[AlertResponse]:
    return service.list_alerts()