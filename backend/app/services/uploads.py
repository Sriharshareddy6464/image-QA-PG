from fastapi import HTTPException, UploadFile

from app.config import ALLOWED_IMAGE_TYPES, MAX_IMAGE_BYTES


async def validate_image(label: str, upload: UploadFile) -> tuple[bytes, str]:
    if upload.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=415,
            detail=(
                f"{label}: unsupported type '{upload.content_type}'. "
                f"Use JPEG, PNG or WebP."
            ),
        )

    data = await upload.read()
    if not data:
        raise HTTPException(status_code=400, detail=f"{label}: file is empty.")
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"{label}: file exceeds {MAX_IMAGE_BYTES // (1024 * 1024)} MB.",
        )

    return data, upload.content_type
