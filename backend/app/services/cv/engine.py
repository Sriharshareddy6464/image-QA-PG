import importlib.util
import time
from typing import Any

from app.config import (
    CV_ANALYSIS_CACHE_TTL_SECONDS,
    CV_DEVICE,
    CV_ENABLED,
    CV_IMAGE_MAX_DIMENSION,
    DEPTH_ESTIMATION_ENABLED,
    MEDIAPIPE_ENABLED,
    OCR_ENABLED,
    SEGMENTATION_ENABLED,
    YOLO_ENABLED,
)
from app.services.cv import depth, detector, landmarks, ocr, opencv_analyzer, segmentation, spatial


def _error(exc: Exception) -> str:
    return f"{exc.__class__.__name__}: {str(exc)[:240]}"


def analyze_image(data: bytes) -> dict[str, Any]:
    """Run every enabled local module over one image and return evidence."""
    started = time.perf_counter()
    base = opencv_analyzer.load(data, max_dimension=CV_IMAGE_MAX_DIMENSION)
    if base.get("status") != "ok":
        return {
            "status": "failed",
            "error": base.get("error") or "OpenCV could not read the image.",
            "engine": {"device": CV_DEVICE, "modules": {"opencv": "unavailable"}},
            "duration_ms": int((time.perf_counter() - started) * 1000),
            "cache_ttl_seconds": CV_ANALYSIS_CACHE_TTL_SECONDS,
        }

    image = base["image"]
    geometry = base["geometry"]
    evidence: dict[str, Any] = {
        "status": "ok",
        "engine": {
            "device": CV_DEVICE,
            "modules": {"opencv": "ok"},
        },
        "image": geometry,
        "quality": base["quality"],
        "colors": base["colors"],
    }

    detection_result: dict[str, Any]
    if YOLO_ENABLED:
        try:
            detection_result = detector.detect(image)
        except Exception as exc:  # model download/GPU failures are isolated
            detection_result = {"status": "failed", "error": _error(exc), "detections": []}
    else:
        detection_result = {"status": "disabled", "detections": []}
    evidence["detections"] = detection_result
    evidence["engine"]["modules"]["yolo"] = detection_result.get("status", "failed")

    detections = detection_result.get("detections") or []
    evidence["spatial"] = spatial.build(
        detections, geometry["width"], geometry["height"], depth=depth.status()
    )

    if SEGMENTATION_ENABLED:
        try:
            evidence["segmentation"] = segmentation.segment(image)
        except Exception as exc:
            evidence["segmentation"] = {"status": "failed", "error": _error(exc)}
    else:
        evidence["segmentation"] = {"status": "disabled"}
    evidence["engine"]["modules"]["segmentation"] = evidence["segmentation"].get("status")

    if OCR_ENABLED:
        try:
            evidence["ocr"] = ocr.extract(image)
        except Exception as exc:
            evidence["ocr"] = {"status": "failed", "error": _error(exc), "lines": []}
    else:
        evidence["ocr"] = {"status": "disabled", "lines": []}
    evidence["engine"]["modules"]["ocr"] = evidence["ocr"].get("status")

    if MEDIAPIPE_ENABLED:
        try:
            evidence["landmarks"] = landmarks.extract(image)
        except Exception as exc:
            evidence["landmarks"] = {"status": "failed", "error": _error(exc)}
    else:
        evidence["landmarks"] = {"status": "disabled"}
    evidence["engine"]["modules"]["landmarks"] = evidence["landmarks"].get("status")

    if DEPTH_ESTIMATION_ENABLED:
        try:
            evidence["depth"] = depth.estimate(image)
        except Exception as exc:
            evidence["depth"] = {"status": "failed", "error": _error(exc)}
    else:
        evidence["depth"] = {"status": "disabled"}

    evidence["duration_ms"] = int((time.perf_counter() - started) * 1000)
    evidence["cache_ttl_seconds"] = CV_ANALYSIS_CACHE_TTL_SECONDS
    return evidence


def _module(flag: bool, package: str | tuple[str, ...]) -> str:
    if not flag:
        return "disabled"
    names = (package,) if isinstance(package, str) else package
    installed = any(importlib.util.find_spec(name) is not None for name in names)
    return "ready" if installed else "unavailable"


def engine_status() -> dict[str, Any]:
    """Report module readiness without loading any model into memory."""
    return {
        "enabled": CV_ENABLED,
        "device": CV_DEVICE,
        "modules": {
            "opencv": "ready" if opencv_analyzer.available() else "unavailable",
            "yolo": _module(YOLO_ENABLED, "ultralytics"),
            "segmentation": _module(SEGMENTATION_ENABLED, "ultralytics"),
            "ocr": _module(OCR_ENABLED, ("pytesseract", "paddleocr")),
            "mediapipe": _module(MEDIAPIPE_ENABLED, "mediapipe"),
            "depth": _module(DEPTH_ESTIMATION_ENABLED, "torch"),
        },
    }
