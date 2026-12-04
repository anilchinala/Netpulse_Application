"""SQLAlchemy repository implementation for persistent SQLite storage."""

from datetime import UTC

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import AlertRow, DeviceRow
from app.models import (
    AlertResponse,
    DeviceAlertCount,
    DeviceAnalytics,
    DeviceCreate,
    DeviceResponse,
    DeviceStatus,
    DeviceTypeAnalytics,
    LatestDeviceAlert,
)


class SQLAlchemyDeviceRepository:
    """Read and write device and alert rows using a SQLAlchemy session."""

    def __init__(self, session: Session) -> None:
        """Bind this repository to the request database session."""
        self.session = session

    @staticmethod
    def _to_device(row: DeviceRow) -> DeviceResponse:
        """Convert a database device row into an API response model."""
        return DeviceResponse(
            device_id=row.device_id,
            name=row.name,
            device_type=row.device_type,
            ip_address=row.ip_address,
            status=row.status,
        )

    def add_device(self, device: DeviceCreate) -> DeviceResponse:
        """Stage a new device row and return its response representation."""
        row = DeviceRow(
            device_id=device.device_id,
            name=device.name,
            device_type=device.device_type,
            ip_address=str(device.ip_address),
            status=device.status,
        )
        self.session.add(row)
        self.session.flush()
        return self._to_device(row)

    def list_devices(self) -> list[DeviceResponse]:
        """Query all device rows and convert them to response models."""
        return [
            self._to_device(row)
            for row in self.session.scalars(select(DeviceRow)).all()
        ]

    def get_device(self, device_id: str) -> DeviceResponse | None:
        """Query one device ID and return its response or None."""
        row = self.session.scalar(
            select(DeviceRow).where(DeviceRow.device_id == device_id)
        )
        return self._to_device(row) if row is not None else None

    def update_status(self, device_id: str, status: DeviceStatus) -> DeviceResponse:
        """Update a device row status and return the changed device."""
        row = self.session.scalar(
            select(DeviceRow).where(DeviceRow.device_id == device_id)
        )
        if row is None:
            raise KeyError(device_id)
        row.status = status
        return self._to_device(row)

    def save_alert(self, alert: AlertResponse) -> None:
        """Stage a new alert row in the active database session."""
        self.session.add(
            AlertRow(
                device_id=alert.device_id,
                message=alert.message,
                timestamp=alert.timestamp,
            )
        )

    def list_alerts(self) -> list[AlertResponse]:
        """Query alerts in insertion order and normalize their timestamps."""
        rows = self.session.scalars(select(AlertRow).order_by(AlertRow.id)).all()
        return [
            AlertResponse(
                device_id=row.device_id,
                message=row.message,
                timestamp=row.timestamp.replace(tzinfo=UTC)
                if row.timestamp.tzinfo is None
                else row.timestamp,
            )
            for row in rows
        ]

    def get_device_analytics(self) -> DeviceAnalytics:
        """Aggregate device and alert data without modifying stored records."""
        totals = self.session.execute(
            select(
                func.count(DeviceRow.device_id),
                func.count(case((DeviceRow.status == "online", 1))),
                func.count(case((DeviceRow.status == "offline", 1))),
            )
        ).one()
        type_rows = self.session.execute(
            select(
                DeviceRow.device_type,
                func.count(case((DeviceRow.status == "online", 1))),
                func.count(case((DeviceRow.status == "offline", 1))),
            )
            .where(or_(DeviceRow.status == "online", DeviceRow.status == "offline"))
            .group_by(DeviceRow.device_type)
            .order_by(DeviceRow.device_type)
        ).all()
        alert_count = func.count(AlertRow.id)
        alert_counts = self.session.execute(
            select(
                DeviceRow.device_id, DeviceRow.name, alert_count.label("alert_count")
            )
            .outerjoin(AlertRow, AlertRow.device_id == DeviceRow.device_id)
            .group_by(DeviceRow.device_id, DeviceRow.name)
            .order_by(DeviceRow.device_id)
        ).all()
        repeated = self.session.execute(
            select(
                DeviceRow.device_id, DeviceRow.name, alert_count.label("alert_count")
            )
            .join(AlertRow, AlertRow.device_id == DeviceRow.device_id)
            .group_by(DeviceRow.device_id, DeviceRow.name)
            .having(alert_count > 1)
            .order_by(alert_count.desc(), DeviceRow.device_id)
        ).all()
        ranked_alerts = select(
            AlertRow.id.label("id"),
            AlertRow.device_id.label("device_id"),
            AlertRow.message.label("message"),
            AlertRow.timestamp.label("timestamp"),
            func.row_number()
            .over(
                partition_by=AlertRow.device_id,
                order_by=(AlertRow.timestamp.desc(), AlertRow.id.desc()),
            )
            .label("rank"),
        ).subquery()
        latest = self.session.execute(
            select(ranked_alerts, DeviceRow.name)
            .join(
                DeviceRow,
                and_(
                    DeviceRow.device_id == ranked_alerts.c.device_id,
                    ranked_alerts.c.rank == 1,
                ),
            )
            .order_by(ranked_alerts.c.timestamp.desc(), ranked_alerts.c.id.desc())
        ).all()
        return DeviceAnalytics(
            total_devices=totals[0],
            online_count=totals[1],
            offline_count=totals[2],
            device_types=[
                DeviceTypeAnalytics(
                    device_type=row[0], online_count=row[1], offline_count=row[2]
                )
                for row in type_rows
            ],
            total_alerts=self.session.scalar(select(func.count(AlertRow.id))) or 0,
            alert_counts=[
                DeviceAlertCount(device_id=row[0], name=row[1], alert_count=row[2])
                for row in alert_counts
            ],
            repeated_alert_devices=[
                DeviceAlertCount(device_id=row[0], name=row[1], alert_count=row[2])
                for row in repeated
            ],
            latest_alerts=[
                LatestDeviceAlert(
                    id=row.id,
                    device_id=row.device_id,
                    name=row.name,
                    message=row.message,
                    timestamp=row.timestamp.replace(tzinfo=UTC)
                    if row.timestamp.tzinfo is None
                    else row.timestamp,
                )
                for row in latest
            ],
        )
