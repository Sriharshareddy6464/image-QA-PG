import io

import numpy as np

from app.config import CV_IMAGE_MAX_DIMENSION

try:
    import cv2
except Exception:  # pragma: no cover - optional dependency
    cv2 = None


def available() -> bool:
    return cv2 is not None


def load(data: bytes, *, max_dimension: int | None = None) -> dict:
    if cv2 is None:
        return {"status": "unavailable", "error": "OpenCV is not installed."}
    buffer = np.frombuffer(data, dtype=np.uint8)
    image = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    if image is None:
        return {"status": "failed", "error": "Image bytes could not be decoded."}

    height, width = image.shape[:2]
    limit = max_dimension or CV_IMAGE_MAX_DIMENSION
    scale = 1.0
    if max(height, width) > limit:
        scale = limit / max(height, width)
        image = cv2.resize(
            image,
            (max(1, int(width * scale)), max(1, int(height * scale))),
            interpolation=cv2.INTER_AREA,
        )

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blur = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(gray.mean())
    contrast = float(gray.std())
    edges = cv2.Canny(gray, 80, 160)
    edge_density = float(edges.mean() / 255.0)

    colors = _dominant_colors(image)
    flags: list[str] = []
    if blur < 45:
        flags.append("low_sharpness")
    if brightness < 35:
        flags.append("underexposed")
    if brightness > 225:
        flags.append("overexposed")
    if contrast < 18:
        flags.append("low_contrast")

    return {
        "status": "ok",
        "image": image,
        "geometry": {
            "width": int(width),
            "height": int(height),
            "analysis_width": int(image.shape[1]),
            "analysis_height": int(image.shape[0]),
            "scale": round(scale, 4),
            "aspect_ratio": round(width / height, 3) if height else None,
            "channels": 3,
            "orientation": _orientation(width, height),
        },
        "quality": {
            "blur_variance": round(blur, 2),
            "brightness": round(brightness, 2),
            "contrast": round(contrast, 2),
            "edge_density": round(edge_density, 4),
            "flags": flags,
            "usable": blur >= 18 and 20 <= brightness <= 240,
        },
        "colors": colors,
    }


def _orientation(width: int, height: int) -> str:
    if width > height * 1.08:
        return "landscape"
    if height > width * 1.08:
        return "portrait"
    return "square"


def _dominant_colors(image: "np.ndarray", k: int = 4) -> dict:
    small = cv2.resize(image, (96, 96), interpolation=cv2.INTER_AREA)
    small = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
    pixels = small.reshape(-1, 3).astype(np.float32)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 12, 1.0)
    try:
        _, labels, centers = cv2.kmeans(
            pixels, k, None, criteria, 3, cv2.KMEANS_PP_CENTERS
        )
        counts = np.bincount(labels.flatten(), minlength=k)
        order = np.argsort(counts)[::-1]
        total = int(counts.sum()) or 1
        palette = [
            {
                "rgb": [int(value) for value in centers[index]],
                "hex": "#{:02x}{:02x}{:02x}".format(
                    *[int(value) for value in centers[index]]
                ),
                "ratio": round(float(counts[index]) / total, 3),
            }
            for index in order
        ]
    except Exception:
        palette = []
    average = small.reshape(-1, 3).mean(axis=0)
    return {
        "dominant": palette,
        "average_rgb": [int(value) for value in average],
        "average_hex": "#{:02x}{:02x}{:02x}".format(*[int(value) for value in average]),
    }
