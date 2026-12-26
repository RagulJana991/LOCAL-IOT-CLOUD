import hashlib
import os
import tempfile
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

CHUNK_SIZE = 1024 * 1024  # 1 MB


async def stream_firmware_upload(
    upload: UploadFile,
    max_bytes: int,
    staging_dir: Path,
) -> tuple[Path, int, str]:
    staging_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    total_bytes = 0
    temp_path: Path | None = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=staging_dir,
            suffix=".part",
            delete=False,
        ) as temp_file:
            temp_path = Path(temp_file.name)
            while True:
                chunk = await upload.read(CHUNK_SIZE)
                if not chunk:
                    break

                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"Firmware file exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB.",
                    )

                digest.update(chunk)
                temp_file.write(chunk)

        if total_bytes == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Firmware file is empty.",
            )

        return temp_path, total_bytes, digest.hexdigest()

    except Exception:
        if temp_path and temp_path.exists():
            temp_path.unlink()
        raise


def promote_firmware_file(
    staged_path: Path,
    storage_dir: Path,
) -> Path:
    storage_dir.mkdir(parents=True, exist_ok=True)
    final_path = storage_dir / f"{uuid.uuid4().hex}.bin"
    try:
        os.replace(staged_path, final_path)
        return final_path
    except Exception:
        staged_path.unlink(missing_ok=True)
        raise
