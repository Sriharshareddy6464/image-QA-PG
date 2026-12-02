import importlib.util
import threading

import numpy as np

from app.config import CV_DEVICE, YOLO_MODEL

_model = None
_model_error: str | None = None
_lock = threading.Lock()


def _resolve_device() -> str:
    if CV_DEVICE not in {"auto", ""}:
        return CV_DEVICE
    try:
        import torch

        return "0" if torch.cuda.is_available() else "cpu"
    except Exception:
        return "cpu"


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
            _model = YOLO(YOLO_MODEL)
        except Exception as exc:
            _model_error = f"YOLO model '{YOLO_MODEL}' could not load: {exc}"
            raise RuntimeError(_model_error)
        return _model


def detect(image: "np.ndarray", *, confidence: float = 0.25) -> dict:
    if importlib.util.find_spec("ultralytics") is None:
        return {
            "status": "unavailable",
            "error": "ultralytics is not installed; object detection is skipped.",
            "detections": [],
            "counts": {"total": 0, "person": 0},
            "note": "Install requirements-cv.txt to enable YOLO object detection.",
        }
    model = load_model()
    device = _resolve_device()
    results = model.predict(
        image, conf=confidence, device=device, verbose=False, imgsz=960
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
        "detections": detections[:80],
        "counts": {"total": len(detections), "person": person_count},
        "note": "Object detection does not establish character identity.",
    }
