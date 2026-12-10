"""Image validation, decoding and preparation shared by every CV module.

The source bytes are never written or modified. All transformations are
recorded so analysis-space coordinates can be mapped back to the original
image. EXIF orientation is applied by OpenCV during decode (the default
`imdecode` behaviour); the original file on disk is untouched.
"""

from dataclasses import dataclass, field

import numpy as np

from app.config import CV_IMAGE_MAX_DIMENSION, MAX_IMAGE_BYTES

try:
    import cv2
except Exception:  # pragma: no cover - optional dependency
    cv2 = None


@dataclass
class PreparedImage:
    status: str
    error: str | None = None
    error_code: str | None = None
    image: "np.ndarray | None" = None
    original_width: int = 0
    original_height: int = 0
    analysis_width: int = 0
    analysis_height: int = 0
    scale: float = 1.0
    channels: int = 0
    resize_applied: bool = False
    source_bytes: int = 0
    decoder: str = "opencv"
    transformations: list[str] = field(default_factory=list)

    def geometry(self) -> dict:
        return {
            "width": self.original_width,
            "height": self.original_height,
            "analysis_width": self.analysis_width,
            "analysis_height": self.analysis_height,
            "scale": round(self.scale, 6),
            "aspect_ratio": (
                round(self.original_width / self.original_height, 3)
                if self.original_height
                else None
            ),
            "channels": self.channels,
            "orientation": _orientation(self.original_width, self.original_height),
        }

    def metadata(self) -> dict:
        return {
            "decoder": self.decoder,
            "source_bytes": self.source_bytes,
            "original_pixel_space": "source_image_pixels",
            "analysis_pixel_space": "resized_analysis_pixels",
            "original": {
                "width": self.original_width,
                "height": self.original_height,
            },
            "analysis": {
                "width": self.analysis_width,
                "height": self.analysis_height,
            },
            "scale": round(self.scale, 6),
            "resize_applied": self.resize_applied,
            "exif_orientation_handling": "opencv_decode_default",
            "transformations": list(self.transformations),
        }


def _orientation(width: int, height: int) -> str:
    if width > height * 1.08:
        return "landscape"
    if height > width * 1.08:
        return "portrait"
    return "square"


def to_source_pixels(x: float, y: float, scale: float) -> tuple[float, float]:
    """Map an analysis-space point back to original image pixels."""
    return (x / scale, y / scale)


def to_source_bbox(
    x1: float, y1: float, x2: float, y2: float, scale: float
) -> tuple[float, float, float, float]:
    """Map an analysis-space bbox back to original image pixels."""
    return (x1 / scale, y1 / scale, x2 / scale, y2 / scale)


def prepare(
    data: bytes,
    *,
    max_dimension: int | None = None,
    max_bytes: int | None = None,
) -> PreparedImage:
    """Decode and downscale one image without mutating the source bytes."""
    if cv2 is None:
        return PreparedImage(
            status="unavailable",
            error="OpenCV is not installed.",
            error_code="opencv_missing",
            source_bytes=len(data or b""),
        )

    payload = data or b""
    limit_bytes = max_bytes if max_bytes is not None else MAX_IMAGE_BYTES
    if not payload:
        return PreparedImage(
            status="failed",
            error="Image payload is empty.",
            error_code="empty",
        )
    if len(payload) > limit_bytes:
        return PreparedImage(
            status="failed",
            error=f"Image payload exceeds {limit_bytes} bytes.",
            error_code="too_large",
            source_bytes=len(payload),
        )

    buffer = np.frombuffer(payload, dtype=np.uint8)
    image = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    if image is None or image.size == 0:
        return PreparedImage(
            status="failed",
            error="Image bytes could not be decoded.",
            error_code="decode_failed",
            source_bytes=len(payload),
        )

    original_height, original_width = image.shape[:2]
    limit = max_dimension or CV_IMAGE_MAX_DIMENSION
    scale = 1.0
    transformations: list[str] = ["decoded_bgr"]
    if max(original_height, original_width) > limit:
        scale = limit / max(original_height, original_width)
        image = cv2.resize(
            image,
            (max(1, int(original_width * scale)), max(1, int(original_height * scale))),
            interpolation=cv2.INTER_AREA,
        )
        transformations.append("downscaled_long_edge")

    analysis_height, analysis_width = image.shape[:2]
    return PreparedImage(
        status="ok",
        image=image,
        original_width=int(original_width),
        original_height=int(original_height),
        analysis_width=int(analysis_width),
        analysis_height=int(analysis_height),
        scale=scale,
        channels=int(image.shape[2]) if image.ndim == 3 else 1,
        resize_applied=scale < 1.0,
        source_bytes=len(payload),
        transformations=transformations,
    )
