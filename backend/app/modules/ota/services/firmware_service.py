import hashlib
import os
import tempfile
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.modules.ota.models.firmware import Firmware, FirmwareStatus
from app.modules.ota.repositories.firmware_repository import (
    FirmwareRepository,
)
from app.modules.ota.services.firmware_storage import (
    promote_firmware_file,
    stream_firmware_upload,
)
from app.modules.ota.services.signature_service import (
    FirmwareSignatureService,
)


class FirmwareService:

    @staticmethod
    async def stage_firmware_upload(
        upload: UploadFile,
        max_bytes: int,
        staging_dir: Path,
    ) -> tuple[Path, int, str]:
        return await stream_firmware_upload(
            upload=upload,
            max_bytes=max_bytes,
            staging_dir=staging_dir,
        )

    @staticmethod
    async def upload_firmware(
        db: Session,
        upload: UploadFile,
        organization_id: str,
        created_by: str | None,
        name: str,
        version: str,
        target_device_type: str,
        storage_dir: Path,
        staging_dir: Path,
        max_bytes: int,
        description: str | None = None,
        changelog: str | None = None,
        target_hardware_version: str | None = None,
    ) -> Firmware:
        staged_path: Path | None = None
        final_path: Path | None = None
        try:
            staged_path, file_size, checksum = (
                await stream_firmware_upload(
                    upload=upload,
                    max_bytes=max_bytes,
                    staging_dir=staging_dir,
                )
            )
            final_path = promote_firmware_file(
                staged_path=staged_path,
                storage_dir=storage_dir,
            )
            staged_path = None

            firmware = Firmware(
                organization_id=organization_id,
                created_by=created_by,
                name=name,
                version=version,
                description=description,
                changelog=changelog,
                target_device_type=target_device_type,
                target_hardware_version=target_hardware_version,
                file_path=str(final_path),
                original_filename=upload.filename or "firmware.bin",
                file_size_bytes=file_size,
                checksum_sha256=checksum,
                status=FirmwareStatus.DRAFT.value,
            )

            created_firmware = FirmwareRepository.create(db, firmware)
            db.commit()
            db.refresh(created_firmware)
            return created_firmware
        except Exception:
            if staged_path and staged_path.exists():
                staged_path.unlink(missing_ok=True)
            if final_path and final_path.exists():
                final_path.unlink(missing_ok=True)
            db.rollback()
            raise


    @staticmethod
    def create_firmware(
        db: Session,
        firmware: Firmware,
    ) -> Firmware:
        try:
            created_firmware = FirmwareRepository.create(db, firmware)
            db.commit()
            db.refresh(created_firmware)
            return created_firmware
        except Exception:
            db.rollback()
            raise

    @staticmethod
    def get_firmware(
        db: Session,
        firmware_id: str,
        organization_id: str,
    ) -> Firmware | None:
        return FirmwareRepository.get_by_id(
            db,
            firmware_id,
            organization_id,
        )

    @staticmethod
    def list_firmware(
        db: Session,
        organization_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Firmware]:
        limit = max(1, min(limit, 100))
        offset = max(0, offset)

        return FirmwareRepository.list_by_organization(
            db,
            organization_id,
            limit,
            offset,
        )

    @staticmethod
    def verify_firmware(
        db: Session,
        firmware_id: str,
        organization_id: str,
        public_key_path: str,
    ) -> Firmware:
        firmware = FirmwareRepository.get_by_id(
            db,
            firmware_id,
            organization_id,
        )
        if firmware is None:
            raise ValueError("Firmware not found.")
        if firmware.status != "DRAFT":
            raise ValueError(
                "Only DRAFT firmware can be verified."
            )
        if not firmware.signature:
            raise ValueError(
                "Firmware signature is missing."
            )
        firmware_path = Path(firmware.file_path)
        if not firmware_path.is_file():
            raise ValueError(
                "Firmware file is missing from storage."
            )

        digest = hashlib.sha256()
        with open(firmware_path, "rb") as f:
            while chunk := f.read(1024 * 1024):
                digest.update(chunk)

        if digest.hexdigest() != firmware.checksum_sha256:
            raise ValueError("Stored firmware file checksum mismatch.")

        payload = firmware_path.read_bytes()
        is_valid = FirmwareSignatureService.verify_rsa_signature(
            payload=payload,
            signature_base64=firmware.signature,
            public_key_path=public_key_path,
        )
        if not is_valid:
            raise ValueError("Firmware digital signature verification failed.")

        firmware.status = FirmwareStatus.VERIFIED.value
        db.commit()
        db.refresh(firmware)
        return firmware

    @staticmethod
    def release_firmware(
        db: Session,
        firmware_id: str,
        organization_id: str,
    ) -> Firmware:
        firmware = FirmwareRepository.get_by_id(
            db,
            firmware_id,
            organization_id,
        )
        if firmware is None:
            raise ValueError("Firmware not found.")
        if firmware.status != "VERIFIED":
            raise ValueError(
                "Only VERIFIED firmware can be released."
            )
        try:
            firmware.status = "RELEASED"
            db.commit()
            db.refresh(firmware)
            return firmware
        except Exception:
            db.rollback()
            raise

    @staticmethod
    def revoke_firmware(
        db: Session,
        firmware_id: str,
        organization_id: str,
    ) -> Firmware:
        firmware = FirmwareRepository.get_by_id(
            db,
            firmware_id,
            organization_id,
        )
        if firmware is None:
            raise ValueError("Firmware not found.")
        if firmware.status != "RELEASED":
            raise ValueError(
                "Only RELEASED firmware can be revoked."
            )
        try:
            firmware.status = "REVOKED"
            db.commit()
            db.refresh(firmware)
            return firmware
        except Exception:
            db.rollback()
            raise
