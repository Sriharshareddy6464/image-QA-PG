import importlib.util
import threading
from pathlib import Path

import numpy as np

from app.config import (
    CV_INFERENCE_IMAGE_SIZE,
    CV_MODEL_DIR,
    CV_SEGMENTATION_CONFIDENCE,
    YOLO_SEG_MODEL,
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


def _load():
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
            _model = YOLO(_weights(YOLO_SEG_MODEL))
        except Exception as exc:
            _model_error = f"Segmentation model '{YOLO_SEG_MODEL}' could not load: {exc}"
            raise RuntimeError(_model_error)
        return _model


def segment(
    image: "np.ndarray", *, confidence: float = CV_SEGMENTATION_CONFIDENCE
) -> dict:
    if importlib.util.find_spec("ultralytics") is None:
        return {
            "status": "unavailable",
            "error": "ultralytics is not installed; segmentation is skipped.",
            "regions": [],
            "note": "Install requirements-cv.txt to enable instance segmentation.",
        }
    model = _load()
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
    masks_summary: list[dict] = []
    total_pixels = height * width
    covered = 0
    for result in results:
        boxes = getattr(result, "boxes", None)
        masks = getattr(result, "masks", None)
        if boxes is None:
            continue
        for index, box in enumerate(boxes):
            label = str(names.get(int(box.cls[0]), int(box.cls[0])))
            area_pixels = 0
            if masks is not None and masks.data is not None and index < len(masks.data):
                mask = masks.data[index].cpu().numpy() > 0.5
                area_pixels = int(mask.sum())
                covered += area_pixels
            masks_summary.append(
                {
                    "class": label,
                    "confidence": round(float(box.conf[0]), 4),
                    "area_ratio": round(area_pixels / total_pixels, 4),
                }
            )
    return {
        "status": "ok",
        "model": YOLO_SEG_MODEL,
        "device": device,
        "threshold": confidence,
        "coordinate_space": "analysis_image_pixels",
        "analysis_size": {"width": int(width), "height": int(height)},
        "regions": masks_summary[:40],
        "foreground_ratio": round(min(covered, total_pixels) / total_pixels, 4),
        "note": "Instance masks are approximate regions, not production cut-outs.",
    }
