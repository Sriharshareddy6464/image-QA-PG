import threading

import numpy as np

from app.config import CV_DEVICE, YOLO_SEG_MODEL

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
            _model = YOLO(YOLO_SEG_MODEL)
        except Exception as exc:
            _model_error = f"Segmentation model '{YOLO_SEG_MODEL}' could not load: {exc}"
            raise RuntimeError(_model_error)
        return _model


def segment(image: "np.ndarray", *, confidence: float = 0.25) -> dict:
    model = _load()
    device = _resolve_device()
    results = model.predict(
        image, conf=confidence, device=device, verbose=False, imgsz=960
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
        "regions": masks_summary[:40],
        "foreground_ratio": round(min(covered, total_pixels) / total_pixels, 4),
        "note": "Instance masks are approximate regions, not production cut-outs.",
    }
