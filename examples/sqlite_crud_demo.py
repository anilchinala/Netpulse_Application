from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.database import Base
from app.db.models import DeviceRow
from app.models import DeviceCreate
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository
from app.services.device_service import DeviceService


def main() -> None:
    """Create, read, update, and delete a device row for demonstration."""
    with TemporaryDirectory() as directory:
        database_path = Path(directory) / "crud_demo.db"
        engine = create_engine(f"sqlite:///{database_path}")
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        try:
            with factory.begin() as session:
                service = DeviceService(SQLAlchemyDeviceRepository(session))
                device = DeviceCreate(
                    device_id="DEMO-1",
                    name="Demo Router",
                    device_type="router",
                    ip_address="192.168.10.1",
                )
                print(f"Create: {service.register_device(device).device_id}")
                print(f"Read: {service.get_device(device.device_id).status}")
                print(
                    f"Update: {service.update_status(device.device_id, 'offline').status}"
                )
                row = session.get(DeviceRow, device.device_id)
                if row is None:
                    raise RuntimeError("Demo device was not found")
                session.delete(row)
                session.flush()
                print(
                    f"Delete: {device.device_id}, remaining devices: {len(service.list_devices())}"
                )
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
