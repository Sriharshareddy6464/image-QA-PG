"""Runtime model registry for the local CV engine.

Status vocabulary:

- ``available``  package present, model not loaded or smoke-tested yet
- ``ready``      a functional check or model load succeeded
- ``loading``    reserved for async loaders
- ``unavailable`` package or engine binary missing
- ``failed``     package present but the probe or last load failed
- ``disabled``   switched off by configuration

A module is never reported ``ready`` merely because its package imports.
"""

import importlib.metadata
import importlib.util
import shutil
import threading
import time
from pathlib import Path
from typing import Any

from app.config import (
    CV_CLASSIFICATION_ENABLED,
    CV_CLASSIFICATION_MODEL_ID,
    CV_DETECTION_ENABLED,
    CV_DETECTION_LICENSE,
    CV_DETECTION_MODEL_ID,
    CV_DETECTION_MODEL_VERSION,
    CV_DETECTION_SHA256,
    CV_DETECTION_SOURCE,
    CV_MODEL_DIR,
    DEPTH_ESTIMATION_ENABLED,
    MEDIAPIPE_ENABLED,
    OCR_ENABLED,
    SEGMENTATION_ENABLED,
    YOLO_SEG_MODEL,
)
from app.services.cv import classifier, device, detector, opencv_analyzer, segmentation, taxonomy

_CACHE_TTL_SECONDS = 30.0
_lock = threading.Lock()
_cache: dict[str, dict[str, Any]] | None = None
_cached_at = 0.0

MODULE_ORDER = (
    "opencv",
    "yolo",
    "segmentation",
    "classification",
    "ocr",
    "mediapipe",
    "depth",
)


def _installed(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _version(distribution: str) -> str | None:
    try:
        return importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        return None
    except Exception:
        return None


def _artifact(name: str) -> tuple[str, bool]:
    path = Path(name)
    if not path.is_absolute():
        path = CV_MODEL_DIR / name
    return str(path), path.is_file()


def _entry(
    *,
    module_id: str,
    name: str,
    task: str,
    framework: str,
    status: str,
    enabled: bool,
    availability: bool,
    model: str | None = None,
    version: str | None = None,
    device_name: str = "n/a",
    error: str | None = None,
    note: str | None = None,
    artifact: str | None = None,
    verified: bool = False,
) -> dict[str, Any]:
    return {
        "id": module_id,
        "name": name,
        "task": task,
        "framework": framework,
        "model": model,
        "version": version,
        "status": status,
        "enabled": enabled,
        "installed": availability or status in {"ready", "available", "loading"},
        "availability": availability,
        "device": device_name,
        "error": error,
        "note": note,
        "artifact": artifact,
        "verified": verified,
    }


def _opencv_entry() -> dict[str, Any]:
    if not opencv_analyzer.available():
        return _entry(
            module_id="opencv",
            name="OpenCV",
            task="image_processing",
            framework="opencv",
            status="unavailable",
            enabled=True,
            availability=False,
            error="OpenCV is not installed.",
        )
    try:
        import cv2
        import numpy as np

        ok, encoded = cv2.imencode(".png", np.zeros((8, 8, 3), np.uint8))
        decoded = cv2.imdecode(encoded, cv2.IMREAD_COLOR) if ok else None
        if not ok or decoded is None or decoded.shape[:2] != (8, 8):
            raise RuntimeError("encode/decode smoke test failed")
        return _entry(
            module_id="opencv",
            name="OpenCV",
            task="image_processing",
            framework="opencv",
            status="ready",
            enabled=True,
            availability=True,
            model="opencv-headless",
            version=getattr(cv2, "__version__", None),
            device_name="cpu",
            note="Functional encode/decode check passed.",
            verified=True,
        )
    except Exception as exc:
        return _entry(
            module_id="opencv",
            name="OpenCV",
            task="image_processing",
            framework="opencv",
            status="failed",
            enabled=True,
            availability=True,
            version=_version("opencv-python-headless"),
            device_name="cpu",
            error=f"{exc.__class__.__name__}: {str(exc)[:200]}",
        )


def _ultralytics_entry(
    *,
    module_id: str,
    name: str,
    task: str,
    enabled: bool,
    model_name: str,
    loaded: bool,
    load_error: str | None,
    device_name: str,
) -> dict[str, Any]:
    if not enabled:
        return _entry(
            module_id=module_id,
            name=name,
            task=task,
            framework="ultralytics",
            status="disabled",
            enabled=False,
            availability=False,
            model=model_name,
            note="Disabled by configuration.",
        )
    if not _installed("ultralytics"):
        return _entry(
            module_id=module_id,
            name=name,
            task=task,
            framework="ultralytics",
            status="unavailable",
            enabled=True,
            availability=False,
            model=model_name,
            error="ultralytics is not installed.",
            note="Install backend/requirements-cv.txt to enable this module.",
        )
    artifact_path, weights_present = _artifact(model_name)
    version = _version("ultralytics")
    if loaded:
        return _entry(
            module_id=module_id,
            name=name,
            task=task,
            framework="ultralytics",
            status="ready",
            enabled=True,
            availability=True,
            model=model_name,
            version=version,
            device_name=device_name,
            artifact=artifact_path,
            note="Model loaded and used for at least one inference.",
            verified=True,
        )
    if load_error:
        return _entry(
            module_id=module_id,
            name=name,
            task=task,
            framework="ultralytics",
            status="failed",
            enabled=True,
            availability=True,
            model=model_name,
            version=version,
            device_name=device_name,
            artifact=artifact_path,
            error=load_error,
        )
    return _entry(
        module_id=module_id,
        name=name,
        task=task,
        framework="ultralytics",
        status="available",
        enabled=True,
        availability=True,
        model=model_name,
        version=version,
        device_name=device_name,
        artifact=artifact_path,
        note=(
            "Weights present; the model loads on the first analysis."
            if weights_present
            else "The model loads on first analysis; weights download when missing."
        ),
    )


def _detection_entry() -> dict[str, Any]:
    if not CV_DETECTION_ENABLED:
        return _entry(
            module_id="yolo",
            name="YOLOX-Nano object detection",
            task="object_detection",
            framework="onnxruntime",
            status="disabled",
            enabled=False,
            availability=False,
            model=CV_DETECTION_MODEL_ID,
            device_name="cpu",
            note=(
                "Disabled by configuration (CV_DETECTION_ENABLED / YOLO_ENABLED); "
                "detection evidence is empty with status disabled."
            ),
        )
    info = detector.readiness()
    ready = bool(info.get("ready"))
    status = info.get("status") or "failed"
    if ready:
        note = (
            "Pinned ONNX artifact verified (size + SHA-256); ONNX Runtime "
            "initialized; warmup inference succeeded."
        )
    elif status == "unavailable":
        note = (
            "Pinned detector artifact or ONNX Runtime is unavailable; detection "
            "is skipped without network downloads."
        )
    else:
        note = "Detector readiness checks failed; see error and checks."
    entry = _entry(
        module_id="yolo",
        name="YOLOX-Nano object detection",
        task="object_detection",
        framework="onnxruntime",
        status=status,
        enabled=True,
        availability=bool(info.get("availability")),
        model=CV_DETECTION_MODEL_ID,
        version=info.get("runtime_version") or _version("onnxruntime"),
        device_name="cpu",
        error=info.get("error"),
        note=note,
        artifact=str(detector.artifact_path()),
        verified=ready,
    )
    entry.update(
        {
            "model_version": CV_DETECTION_MODEL_VERSION,
            "license": CV_DETECTION_LICENSE,
            "source": CV_DETECTION_SOURCE,
            "sha256": info.get("sha256") or CV_DETECTION_SHA256,
            "coordinate_space": taxonomy.CANONICAL_COORDINATE_SPACE,
            "class_coverage": taxonomy.class_coverage(),
            "identity_scope": taxonomy.IDENTITY_SCOPE,
            "checks": info.get("checks") or {},
            "failure_reasons": info.get("failure_reasons") or [],
        }
    )
    return entry


def _classification_entry() -> dict[str, Any]:
    if not CV_CLASSIFICATION_ENABLED:
        return _entry(
            module_id="classification",
            name="Visual content classification",
            task="image_classification",
            framework="onnxruntime",
            status="disabled",
            enabled=False,
            availability=False,
            model=CV_CLASSIFICATION_MODEL_ID,
            device_name="cpu",
            note="Disabled by configuration; OpenCV evidence only.",
        )
    base = classifier.model_dir()
    version = _version("onnxruntime")
    missing_packages = [
        name for name in ("onnxruntime", "tokenizers") if not _installed(name)
    ]
    missing_files = classifier.missing_artifacts(base)
    artifact_path = str(base / classifier.VISION_FILE)
    if missing_packages or missing_files:
        reasons = []
        if missing_packages:
            reasons.append(f"missing package(s): {', '.join(missing_packages)}")
        if missing_files:
            reasons.append(f"missing file(s): {', '.join(missing_files)}")
        return _entry(
            module_id="classification",
            name="Visual content classification",
            task="image_classification",
            framework="onnxruntime",
            status="unavailable",
            enabled=True,
            availability=False,
            model=CV_CLASSIFICATION_MODEL_ID,
            version=version,
            device_name="cpu",
            artifact=artifact_path,
            error="; ".join(reasons),
            note=(
                "Install backend/requirements-classifier.txt and run "
                "python scripts/download_classifier_model.py to enable CLIP "
                "classification; deterministic OpenCV fallback stays active."
            ),
        )
    if classifier.loaded() and classifier.verified():
        return _entry(
            module_id="classification",
            name="Visual content classification",
            task="image_classification",
            framework="onnxruntime",
            status="ready",
            enabled=True,
            availability=True,
            model=CV_CLASSIFICATION_MODEL_ID,
            version=version,
            device_name="cpu",
            artifact=artifact_path,
            note="CLIP model loaded and used for at least one inference.",
            verified=True,
        )
    if classifier.load_error():
        return _entry(
            module_id="classification",
            name="Visual content classification",
            task="image_classification",
            framework="onnxruntime",
            status="failed",
            enabled=True,
            availability=True,
            model=CV_CLASSIFICATION_MODEL_ID,
            version=version,
            device_name="cpu",
            artifact=artifact_path,
            error=classifier.load_error(),
        )
    return _entry(
        module_id="classification",
        name="Visual content classification",
        task="image_classification",
        framework="onnxruntime",
        status="available",
        enabled=True,
        availability=True,
        model=CV_CLASSIFICATION_MODEL_ID,
        version=version,
        device_name="cpu",
        artifact=artifact_path,
        note="Model files present; loads on the first analysis.",
    )


def _ocr_entry() -> dict[str, Any]:
    if not OCR_ENABLED:
        return _entry(
            module_id="ocr",
            name="OCR",
            task="text_extraction",
            framework="tesseract",
            status="disabled",
            enabled=False,
            availability=False,
            note="Disabled by configuration.",
        )
    binary = shutil.which("tesseract")
    pytesseract = _installed("pytesseract")
    paddle = _installed("paddleocr")

    if pytesseract:
        version = _version("pytesseract")
        if not binary:
            return _entry(
                module_id="ocr",
                name="OCR",
                task="text_extraction",
                framework="tesseract",
                status="failed",
                enabled=True,
                availability=True,
                model="tesseract",
                version=version,
                device_name="cpu",
                error="pytesseract is installed but the tesseract binary is missing.",
            )
        try:
            import pytesseract

            engine_version = str(pytesseract.get_tesseract_version())
            return _entry(
                module_id="ocr",
                name="OCR",
                task="text_extraction",
                framework="tesseract",
                status="ready",
                enabled=True,
                availability=True,
                model="tesseract",
                version=engine_version,
                device_name="cpu",
                note="tesseract binary responded to a version check.",
                verified=True,
            )
        except Exception as exc:
            return _entry(
                module_id="ocr",
                name="OCR",
                task="text_extraction",
                framework="tesseract",
                status="failed",
                enabled=True,
                availability=True,
                model="tesseract",
                version=version,
                device_name="cpu",
                error=f"{exc.__class__.__name__}: {str(exc)[:200]}",
            )
    if paddle:
        return _entry(
            module_id="ocr",
            name="OCR",
            task="text_extraction",
            framework="paddleocr",
            status="available",
            enabled=True,
            availability=True,
            model="paddleocr",
            version=_version("paddleocr"),
            device_name="cpu",
            note="Loads on first OCR request.",
        )
    return _entry(
        module_id="ocr",
        name="OCR",
        task="text_extraction",
        framework="tesseract",
        status="unavailable",
        enabled=True,
        availability=False,
        model="tesseract",
        device_name="cpu",
        error="No OCR Python engine is installed.",
        note=(
            "The tesseract binary is present but pytesseract is not; "
            "install backend/requirements-cv.txt."
            if binary
            else "Install backend/requirements-cv.txt to enable OCR."
        ),
    )


def _mediapipe_entry() -> dict[str, Any]:
    if not MEDIAPIPE_ENABLED:
        return _entry(
            module_id="mediapipe",
            name="MediaPipe landmarks",
            task="landmarks",
            framework="mediapipe",
            status="disabled",
            enabled=False,
            availability=False,
            note="Disabled by configuration.",
        )
    if not _installed("mediapipe"):
        return _entry(
            module_id="mediapipe",
            name="MediaPipe landmarks",
            task="landmarks",
            framework="mediapipe",
            status="unavailable",
            enabled=True,
            availability=False,
            model="face_mesh+pose",
            error="mediapipe is not installed.",
            note="Install backend/requirements-cv.txt to enable landmarks.",
        )
    return _entry(
        module_id="mediapipe",
        name="MediaPipe landmarks",
        task="landmarks",
        framework="mediapipe",
        status="available",
        enabled=True,
        availability=True,
        model="face_mesh+pose",
        version=_version("mediapipe"),
        device_name="cpu",
        note="Loads per analysis; not loaded during health checks.",
    )


def _depth_entry() -> dict[str, Any]:
    if not DEPTH_ESTIMATION_ENABLED:
        return _entry(
            module_id="depth",
            name="Depth estimation",
            task="depth",
            framework="torch",
            status="disabled",
            enabled=False,
            availability=False,
            note="Disabled by configuration; no depth model is shipped.",
        )
    torch_version = _version("torch")
    return _entry(
        module_id="depth",
        name="Depth estimation",
        task="depth",
        framework="torch",
        status="unavailable",
        enabled=True,
        availability=False,
        model=None,
        version=torch_version,
        device_name="cpu",
        error="No monocular depth model is configured.",
        note=(
            "torch is installed but no depth weights are wired in."
            if torch_version
            else "torch is not installed; depth remains unavailable."
        ),
    )


def _legacy_status(entry: dict[str, Any]) -> str:
    if not entry["enabled"]:
        return "disabled"
    if entry["status"] == "failed":
        return "failed"
    if entry["availability"] and entry["status"] in {"ready", "available", "loading"}:
        return "ready"
    return "unavailable"


def _build() -> dict[str, dict[str, Any]]:
    device_info = device.status()
    selected = str(device_info["selected"])
    entries = [
        _opencv_entry(),
        _detection_entry(),
        _ultralytics_entry(
            module_id="segmentation",
            name="YOLO segmentation",
            task="instance_segmentation",
            enabled=SEGMENTATION_ENABLED,
            model_name=YOLO_SEG_MODEL,
            loaded=segmentation.loaded(),
            load_error=segmentation.load_error(),
            device_name=selected,
        ),
        _classification_entry(),
        _ocr_entry(),
        _mediapipe_entry(),
        _depth_entry(),
    ]
    for entry in entries:
        entry["legacy"] = _legacy_status(entry)
    return {entry["id"]: entry for entry in entries}


def snapshot(*, refresh: bool = False) -> dict[str, dict[str, Any]]:
    """Return the cached registry map keyed by module id."""
    global _cache, _cached_at
    with _lock:
        now = time.monotonic()
        if not refresh and _cache is not None and now - _cached_at < _CACHE_TTL_SECONDS:
            return _cache
        _cache = _build()
        _cached_at = now
        return _cache


def invalidate() -> None:
    """Drop the cache after a model load or configuration change."""
    global _cache, _cached_at
    with _lock:
        _cache = None
        _cached_at = 0.0
