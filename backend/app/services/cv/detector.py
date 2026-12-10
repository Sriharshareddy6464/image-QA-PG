import importlib.util
import threading
from pathlib import Path

import numpy as np

from app.config import (
    CV_DETECTION_CONFIDENCE,
    CV_INFERENCE_IMAGE_SIZE,
    CV_MODEL_DIR,
    YOLO_MODEL,
)
from app.services.cv import device as device_manager

_model = None
_model_error: str | None = None
_lock = threading.Lock()


def _weights(name: str) -> str:
    path = Path(name)
    if path.is_absolute():
        return str(path)
    candidate = CV_MODEL_DIR / name
    return str(candidate) if candidate.is_file() else name


def loaded() -> bool:
    return _model is not None


def load_error() -> str | None:
    return _model_error


def load_model():
    global _model, _model_error
    with _lock:
        if _model is not None:
            return _model
        if _model_error:
            raise RuntimeError(_model_error)
        try:
            from ultralytics import YOLO
        except Exception as exc:
            _model_error = f"ultralytics is not installed ({exc.__class__.__name__})"
            raise RuntimeError(_model_error)
        try:
            _model = YOLO(_weights(YOLO_MODEL))
        except Exception as exc:
            _model_error = f"YOLO model '{YOLO_MODEL}' could not load: {exc}"
            raise RuntimeError(_model_error)
        return _model


def detect(
    image: "np.ndarray", *, confidence: float = CV_DETECTION_CONFIDENCE
) -> dict:
    if importlib.util.find_spec("ultralytics") is None:
        return {
            "status": "unavailable",
            "error": "ultralytics is not installed; object detection is skipped.",
            "detections": [],
            "counts": {"total": 0, "person": 0},
            "note": "Install requirements-cv.txt to enable YOLO object detection.",
        }
    model = load_model()
    device = device_manager.resolve_device()
    results = model.predict(
        image,
        conf=confidence,
        device=device,
        verbose=False,
        imgsz=CV_INFERENCE_IMAGE_SIZE,
    )
    names = getattr(model, "names", {}) or {}
    height, width = image.shape[:2]
    detections: list[dict] = []
    for result in results:
        boxes = getattr(result, "boxes", None)
        if boxes is None:
            continue
        for box in boxes:
            x1, y1, x2, y2 = [float(value) for value in box.xyxy[0].tolist()]
            class_id = int(box.cls[0]) if box.cls is not None else -1
            label = str(names.get(class_id, class_id))
            detections.append(
                {
                    "class": label,
                    "class_id": class_id,
                    "confidence": round(float(box.conf[0]), 4),
                    "bbox": {
                        "x1": round(x1 / width, 4),
                        "y1": round(y1 / height, 4),
                        "x2": round(x2 / width, 4),
                        "y2": round(y2 / height, 4),
                    },
                    "bbox_pixels": {
                        "x1": int(x1),
                        "y1": int(y1),
                        "x2": int(x2),
                        "y2": int(y2),
                    },
                }
            )
    person_count = sum(1 for item in detections if item["class"] == "person")
    return {
        "status": "ok",
        "model": YOLO_MODEL,
        "device": device,
        "threshold": confidence,
        "coordinate_space": "analysis_image_pixels",
        "analysis_size": {"width": int(width), "height": int(height)},
        "detections": detections[:80],
        "counts": {"total": len(detections), "person": person_count},
        "note": "Object detection does not establish character identity.",
    }
