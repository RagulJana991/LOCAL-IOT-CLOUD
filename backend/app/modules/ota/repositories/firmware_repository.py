from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.ota.models.firmware import Firmware

class FirmwareRepository:
    @staticmethod
    def create(db:Session, firmware:Firmware) -> Firmware:
        db.add(firmware)
        db.flush()
        return firmware
    @staticmethod
    def get_by_id(
        db:Session,
        firmware_id:str,
        organization_id:str,
    )-> Firmware | None:
        statement= (
            select(Firmware).where(
                Firmware.id == firmware_id,
                Firmware.organization_id == organization_id,
            )
        )
        return db.scalar(statement)

    @staticmethod
    def list_by_organization(
        db:Session,
        organization_id:str,
        limit:int = 50,
        offset: int = 0,
    ) -> list[Firmware]:
        statement = (
            select(Firmware)
            .where(
                Firmware.organization_id == organization_id,
            )
            .order_by(Firmware.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(db.scalars(statement).all())
