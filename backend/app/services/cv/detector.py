"""Pinned local YOLOX-Nano ONNX object detector (M3.2).

The detector uses only the PINNED local YOLOX-Nano ONNX artifact and CPU
ONNX Runtime. It never downloads weights at inference time. Readiness requires
artifact existence, expected size and SHA-256, runtime import, session
initialization and a successful warmup inference; anything less is reported as
structured ``unavailable``/``failed`` evidence while the rest of the CV engine
continues normally.

Coordinates:
- legacy ``bbox`` / ``bbox_pixels`` stay in normalized / resized analysis-image
  pixels for existing consumers;
- canonical ``bbox_source_pixels`` / ``centroid_source_pixels`` / normalized
  boxes use original decoded image pixels via ``preprocess.to_source_bbox`` and
  ``preprocess.to_source_pixels`` (OpenCV applies EXIF orientation at decode;
  the original file is never modified).
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from app.config import (
    CV_DETECTION_ARTIFACT,
    CV_DETECTION_ARTIFACT_SIZE_BYTES,
    CV_DETECTION_CANDIDATE_FLOOR,
    CV_DETECTION_CLASSES,
    CV_DETECTION_CLASS_DENYLIST,
    CV_DETECTION_CONFIDENCE,
    CV_DETECTION_LICENSE,
    CV_DETECTION_LICENSE_NOTE,
    CV_DETECTION_MAX_DETECTIONS,
    CV_DETECTION_MIN_SIZE_PX,
    CV_DETECTION_MODEL_DIR,
    CV_DETECTION_MODEL_ID,
    CV_DETECTION_MODEL_VERSION,
    CV_DETECTION_NMS_IOU,
    CV_DETECTION_SHA256,
    CV_DETECTION_SOURCE,
)
from app.services.cv import preprocess, taxonomy

try:
    import cv2
except Exception:  # pragma: no cover - optional dependency
    cv2 = None


INPUT_SIZE = 416
GRID_STRIDES = (8, 16, 32)
EXPECTED_OUTPUT_CLASSES = 85
_PINNED_SHA256 = "c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d"
DETECTION_ID_SCHEME = (
    "det_0001... deterministic order: accepted sorted then filtered sorted by "
    "(-confidence, class_id, x_min, y_min, x_max, y_max) in source pixels"
)

_LOCK = threading.Lock()
_INFER_LOCK = threading.Lock()
_STATE: dict[str, Any] = {
    "session": None,
    "verified": False,
    "readiness": None,
    "input_name": None,
    "output_name": None,
    "expanded_size": INPUT_SIZE,
}


def _make_grids(inp: int):
    grids, strides = [], []
    for stride in GRID_STRIDES:
        hg, wg = inp // stride, inp // stride
        grid = np.zeros((hg, wg, 2), dtype=np.float32)
        grid[..., 0] = np.arange(wg)[None, :]
        grid[..., 1] = np.arange(hg)[:, None]
        grids.append(grid.reshape(-1, 2))
        strides.append(np.full((hg * wg, 1), stride, dtype=np.float32))
    return np.concatenate(grids, 0), np.concatenate(strides, 0)


_GRIDS, _STRIDES = _make_grids(INPUT_SIZE)
_RAW_SLOTS = int(_GRIDS.shape[0])


def _package_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except Exception:
        return None


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def artifact_path() -> Path:
    path = Path(CV_DETECTION_ARTIFACT)
    if not path.is_absolute():
        path = Path(CV_DETECTION_MODEL_DIR) / path
    return path


def loaded() -> bool:
    return bool(_STATE["verified"] and _STATE["session"] is not None)


def verified() -> bool:
    return bool(_STATE["verified"])


def load_error() -> str | None:
    readiness = _STATE.get("readiness") or {}
    return readiness.get("error")


def reset() -> None:
    """Drop the loaded ONNX session and cached readiness (used by tests)."""
    with _LOCK:
        _STATE.update(
            {
                "session": None,
                "verified": False,
                "readiness": None,
                "input_name": None,
                "output_name": None,
                "expanded_size": INPUT_SIZE,
            }
        )


def _import_onnxruntime():
    import onnxruntime as ort

    return ort


def _session_options(ort):
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    return options


def _provenance(
    *,
    status: str = "static",
    runtime_version: str | None = None,
    providers: list[str] | None = None,
    artifact_file: str | None = None,
    sha256: str | None = None,
    artifact_size_bytes: int | None = None,
    checks: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": CV_DETECTION_MODEL_ID,
        "name": "YOLOX-Nano ONNX (416x416, COCO-80)",
        "version": CV_DETECTION_MODEL_VERSION,
        "framework": "onnxruntime",
        "framework_version": runtime_version or _package_version("onnxruntime"),
        "device": "cpu",
        "providers": providers or ["CPUExecutionProvider"],
        "license": CV_DETECTION_LICENSE,
        "license_note": CV_DETECTION_LICENSE_NOTE,
        "source": CV_DETECTION_SOURCE,
        "artifact": artifact_file or str(artifact_path()),
        "artifact_size_bytes": artifact_size_bytes,
        "sha256": sha256 or CV_DETECTION_SHA256,
        "sha256_expected": CV_DETECTION_SHA256,
        "input_size": [INPUT_SIZE, INPUT_SIZE],
        "class_space": "COCO-80",
        "nms_required_by_architecture": True,
        "nms": "external class-aware NMS outside the ONNX graph",
        "nms_iou": CV_DETECTION_NMS_IOU,
        "preprocessing": taxonomy.ARTIFACT_PREPROCESSING_NOTE,
        "bbox_format": list(taxonomy.BBOX_FORMAT),
        "coordinate_space": taxonomy.CANONICAL_COORDINATE_SPACE,
        "stage_version": taxonomy.STAGE_VERSION,
        "checks": checks or {},
        "readiness": status,
    }


def readiness(refresh: bool = False) -> dict[str, Any]:
    """Verify artifact, runtime, session initialization and warmup inference.

    A module is ready only after all four checks pass. Successful readiness is
    cached for the process lifetime; failed checks are retried so provisioning
    or fixing an artifact can recover without a restart.
    """
    global _STATE
    with _LOCK:
        if not refresh and _STATE["verified"] and _STATE.get("readiness"):
            return _STATE["readiness"]

        path = artifact_path()
        checks: dict[str, Any] = {}
        failure_reasons: list[str] = []
        availability = False
        artifact_size = None
        actual_sha = None
        result: dict[str, Any] = {
            "ready": False,
            "status": "unavailable",
            "availability": False,
            "error": None,
            "error_code": None,
            "failure_reasons": failure_reasons,
            "checks": checks,
            "runtime_version": None,
            "providers": [],
            "model_init_ms": None,
            "warmup_ms": None,
            "sha256": None,
            "artifact": str(path),
            "artifact_size_bytes": None,
        }

        def fail(status: str, code: str, error: str, *, available: bool = False):
            result.update(
                {
                    "ready": False,
                    "status": status,
                    "availability": available,
                    "error": error,
                    "error_code": code,
                    "sha256": actual_sha or (CV_DETECTION_SHA256 if available else None),
                    "artifact_size_bytes": artifact_size,
                }
            )
            _STATE.update(
                {
                    "session": None,
                    "verified": False,
                    "readiness": result,
                    "input_name": None,
                    "output_name": None,
                    "expanded_size": INPUT_SIZE,
                }
            )
            return result

        exists = path.is_file()
        checks["artifact_exists"] = {"ok": exists, "path": str(path)}
        if not exists:
            failure_reasons.append(f"artifact_missing:{path.name}")
            return fail(
                "unavailable",
                "detector_artifact_missing",
                f"Pinned detector artifact is missing: {path}. "
                "Provision it explicitly with scripts/download_detection_model.py --selected; "
                "inference never downloads weights.",
            )

        availability = True
        artifact_size = path.stat().st_size
        size_ok = artifact_size == int(CV_DETECTION_ARTIFACT_SIZE_BYTES)
        checks["artifact_size"] = {
            "ok": size_ok,
            "expected": int(CV_DETECTION_ARTIFACT_SIZE_BYTES),
            "actual": int(artifact_size),
        }
        if not size_ok:
            failure_reasons.append(f"artifact_size_mismatch:{path.name}")
            return fail(
                "failed",
                "detector_artifact_size_mismatch",
                f"Detector artifact size mismatch for {path.name}: "
                f"{artifact_size} != {CV_DETECTION_ARTIFACT_SIZE_BYTES}.",
                available=True,
            )

        actual_sha = sha256_of(path)
        checksum_ok = actual_sha.lower() == CV_DETECTION_SHA256.lower()
        checks["artifact_checksum"] = {
            "ok": checksum_ok,
            "expected": CV_DETECTION_SHA256,
            "actual": actual_sha,
        }
        if not checksum_ok:
            failure_reasons.append(f"artifact_checksum_mismatch:{path.name}")
            return fail(
                "failed",
                "detector_artifact_checksum_mismatch",
                f"Detector artifact checksum mismatch for {path.name}: "
                f"expected {CV_DETECTION_SHA256}, got {actual_sha}.",
                available=True,
            )

        try:
            ort = _import_onnxruntime()
            runtime_version = str(getattr(ort, "__version__", "") or _package_version("onnxruntime") or "")
            providers = list(ort.get_available_providers())
            result["runtime_version"] = runtime_version or None
            result["providers"] = ["CPUExecutionProvider"]
            checks["runtime_import"] = {
                "ok": True,
                "package": "onnxruntime",
                "version": runtime_version,
                "providers": providers,
            }
        except Exception as exc:
            failure_reasons.append(f"runtime_import_failed:onnxruntime:{type(exc).__name__}")
            checks["runtime_import"] = {
                "ok": False,
                "package": "onnxruntime",
                "error": f"{type(exc).__name__}: {str(exc)[:200]}",
            }
            return fail(
                "unavailable",
                "detector_runtime_unavailable",
                "onnxruntime is not installed or could not be imported "
                f"({type(exc).__name__}). Install backend/requirements-detection.txt.",
                available=False,
            )

        session = None
        input_name = None
        output_name = None
        init_started = time.perf_counter()
        try:
            session = ort.InferenceSession(
                str(path),
                sess_options=_session_options(ort),
                providers=["CPUExecutionProvider"],
            )
            inputs = session.get_inputs()
            outputs = session.get_outputs()
            if not inputs or not outputs:
                raise ValueError("ONNX model has no input or output nodes")
            input_name = inputs[0].name
            output_name = outputs[0].name
            in_shape = list(inputs[0].shape)
            if (
                len(in_shape) != 4
                or in_shape[2] != INPUT_SIZE
                or in_shape[3] != INPUT_SIZE
                or (isinstance(in_shape[1], int) and in_shape[1] != 3)
            ):
                raise ValueError(f"Unsupported YOLOX-Nano input shape: {in_shape}")
            out_shape = list(outputs[0].shape)
            if (
                len(out_shape) != 3
                or out_shape[1] != _RAW_SLOTS
                or out_shape[2] != EXPECTED_OUTPUT_CLASSES
            ):
                raise ValueError(f"Unsupported YOLOX-Nano output shape: {out_shape}")
            init_ms = (time.perf_counter() - init_started) * 1000.0
            checks["model_initialized"] = {
                "ok": True,
                "init_ms": round(init_ms, 2),
                "input_names": [item.name for item in inputs],
                "input_shapes": [list(item.shape) for item in inputs],
                "output_names": [item.name for item in outputs],
                "output_shapes": [list(item.shape) for item in outputs],
            }
            result["model_init_ms"] = round(init_ms, 2)
        except Exception as exc:
            init_ms = (time.perf_counter() - init_started) * 1000.0
            checks["model_initialized"] = {
                "ok": False,
                "init_ms": round(init_ms, 2),
                "error": f"{type(exc).__name__}: {str(exc)[:200]}",
            }
            failure_reasons.append(f"model_initialized_failed:{type(exc).__name__}")
            return fail(
                "failed",
                "detector_init_failed",
                f"Detector model initialization failed: {type(exc).__name__}: {str(exc)[:200]}",
                available=True,
            )

        warmup_started = time.perf_counter()
        try:
            warmup_input = np.full((1, 3, INPUT_SIZE, INPUT_SIZE), 114.0, dtype=np.float32)
            outputs_warmup = session.run([output_name], {input_name: warmup_input})
            if not outputs_warmup:
                raise ValueError("Model returned no outputs during warmup")
            _validate_output(outputs_warmup[0])
            warmup_ms = (time.perf_counter() - warmup_started) * 1000.0
            checks["inference_success"] = {
                "ok": True,
                "warmup_ms": round(warmup_ms, 2),
                "output_shape": list(np.asarray(outputs_warmup[0]).shape),
            }
            result["warmup_ms"] = round(warmup_ms, 2)
        except Exception as exc:
            warmup_ms = (time.perf_counter() - warmup_started) * 1000.0
            checks["inference_success"] = {
                "ok": False,
                "warmup_ms": round(warmup_ms, 2),
                "error": f"{type(exc).__name__}: {str(exc)[:200]}",
            }
            failure_reasons.append(f"inference_failed:{type(exc).__name__}")
            return fail(
                "failed",
                "detector_warmup_failed",
                f"Detector warmup inference failed: {type(exc).__name__}: {str(exc)[:200]}",
                available=True,
            )

        result.update(
            {
                "ready": True,
                "status": "ready",
                "availability": True,
                "error": None,
                "error_code": None,
                "sha256": actual_sha,
                "artifact_size_bytes": int(artifact_size),
            }
        )
        _STATE.update(
            {
                "session": session,
                "verified": True,
                "readiness": result,
                "input_name": input_name,
                "output_name": output_name,
                "expanded_size": INPUT_SIZE,
            }
        )
        return result


def _validate_output(output: Any) -> np.ndarray:
    out = np.asarray(output)
    if out.ndim != 3 or out.shape[0] != 1 or out.shape[2] != EXPECTED_OUTPUT_CLASSES:
        raise ValueError(f"Unexpected YOLOX-Nano output shape: {out.shape}")
    if out.shape[1] != _RAW_SLOTS:
        raise ValueError(
            f"Unexpected YOLOX-Nano grid count: {out.shape[1]} != {_RAW_SLOTS}"
        )
    if not np.isfinite(out).all():
        raise ValueError("YOLOX-Nano output contains non-finite values")
    return out


def _clamp_bbox(
    box: tuple[float, float, float, float], width: float, height: float
) -> tuple[float, float, float, float]:
    x1, y1, x2, y2 = box
    return (
        min(max(float(x1), 0.0), float(width)),
        min(max(float(y1), 0.0), float(height)),
        min(max(float(x2), 0.0), float(width)),
        min(max(float(y2), 0.0), float(height)),
    )


def _class_aware_nms(
    boxes: np.ndarray, scores: np.ndarray, class_ids: np.ndarray, iou_threshold: float
) -> list[int]:
    count = len(scores)
    if count == 0:
        return []

    def order_key(index: int):
        box = boxes[index]
        return (
            -float(scores[index]),
            int(class_ids[index]),
            float(box[0]),
            float(box[1]),
            float(box[2]),
            float(box[3]),
        )

    ordered = sorted(range(count), key=order_key)
    by_class: dict[int, list[int]] = {}
    for index in ordered:
        by_class.setdefault(int(class_ids[index]), []).append(index)
    keep: list[int] = []
    for class_id in sorted(by_class):
        candidates = by_class[class_id]
        while candidates:
            best = candidates[0]
            keep.append(best)
            if len(candidates) == 1:
                break
            anchor = boxes[best]
            rest = np.asarray([boxes[j] for j in candidates[1:]], dtype=np.float32)
            xx1 = np.maximum(anchor[0], rest[:, 0])
            yy1 = np.maximum(anchor[1], rest[:, 1])
            xx2 = np.minimum(anchor[2], rest[:, 2])
            yy2 = np.minimum(anchor[3], rest[:, 3])
            inter = np.maximum(0.0, xx2 - xx1) * np.maximum(0.0, yy2 - yy1)
            area_anchor = max(0.0, anchor[2] - anchor[0]) * max(0.0, anchor[3] - anchor[1])
            area_rest = np.maximum(0.0, rest[:, 2] - rest[:, 0]) * np.maximum(
                0.0, rest[:, 3] - rest[:, 1]
            )
            union = area_anchor + area_rest - inter
            iou = np.where(union > 0, inter / np.maximum(union, 1e-9), 0.0)
            candidates = [candidates[0]] + [
                candidates[j + 1] for j in range(len(rest)) if float(iou[j]) <= iou_threshold
            ]
            candidates = candidates[1:]
    return sorted(keep, key=order_key)


def _geometry_for(
    image: np.ndarray, geometry: dict[str, Any] | None
) -> dict[str, Any]:
    analysis_height, analysis_width = int(image.shape[0]), int(image.shape[1])
    if isinstance(geometry, dict):
        width_value = geometry.get("width")
        height_value = geometry.get("height")
        scale_value = geometry.get("scale")
        original_width = int(width_value) if width_value is not None else analysis_width
        original_height = int(height_value) if height_value is not None else analysis_height
        scale = float(scale_value) if scale_value is not None else 1.0
    else:
        original_width, original_height, scale = analysis_width, analysis_height, 1.0
    if original_width <= 0 or original_height <= 0 or scale <= 0.0:
        raise ValueError("Invalid image geometry for detection coordinate mapping")
    return {
        "original_width": original_width,
        "original_height": original_height,
        "analysis_width": analysis_width,
        "analysis_height": analysis_height,
        "scale": scale,
        "scale_reported": float(geometry.get("scale")) if isinstance(geometry, dict) and geometry.get("scale") is not None else round(scale, 6),
    }


def _thresholds(acceptance: float) -> dict[str, Any]:
    return {
        "acceptance_confidence": round(float(acceptance), 4),
        "candidate_floor": round(float(CV_DETECTION_CANDIDATE_FLOOR), 4),
        "min_size_px": int(CV_DETECTION_MIN_SIZE_PX),
        "classes": list(CV_DETECTION_CLASSES),
        "denylisted_classes": list(CV_DETECTION_CLASS_DENYLIST),
        "nms_iou": round(float(CV_DETECTION_NMS_IOU), 4),
        "max_detections": int(CV_DETECTION_MAX_DETECTIONS),
    }


def _empty_counts() -> dict[str, Any]:
    return {
        "total": 0,
        "person": 0,
        "candidates": 0,
        "filtered": 0,
        "truncated": 0,
        "by_group": {},
    }


def _base_payload(
    *,
    status: str,
    geometry: dict[str, Any] | None,
    acceptance: float,
    provenance: dict[str, Any],
    error: str | None = None,
    error_code: str | None = None,
) -> dict[str, Any]:
    image_info = {"width": None, "height": None}
    analysis_info = {"width": None, "height": None}
    scale_value = None
    if geometry:
        image_info = {
            "width": int(geometry["original_width"]),
            "height": int(geometry["original_height"]),
        }
        analysis_info = {
            "width": int(geometry["analysis_width"]),
            "height": int(geometry["analysis_height"]),
        }
        scale_value = geometry.get("scale_reported", round(geometry["scale"], 6))
    payload: dict[str, Any] = {
        "status": status,
        "model": CV_DETECTION_MODEL_ID,
        "model_provenance": provenance,
        "device": "cpu",
        "threshold": round(float(acceptance), 4),
        "thresholds": _thresholds(acceptance),
        "coordinate_space": taxonomy.LEGACY_COORDINATE_SPACE,
        "canonical_coordinate_space": taxonomy.CANONICAL_COORDINATE_SPACE,
        "bbox_format": list(taxonomy.BBOX_FORMAT),
        "image": image_info,
        "analysis_size": analysis_info,
        "scale": scale_value,
        "coordinate_note": taxonomy.COORDINATE_NOTE,
        "detection_id_scheme": DETECTION_ID_SCHEME,
        "detections": [],
        "filtered_detections": [],
        "counts": _empty_counts(),
        "class_coverage": taxonomy.class_coverage(),
        "identity_scope": taxonomy.IDENTITY_SCOPE,
        "limitations": taxonomy.LIMITATIONS,
        "note": taxonomy.STAGE_NOTE,
    }
    if error is not None:
        payload["error"] = error
    if error_code is not None:
        payload["error_code"] = error_code
    return payload


def empty_result(
    image: Any = None,
    *,
    geometry: dict[str, Any] | None = None,
    status: str = "disabled",
    acceptance: float | None = None,
    error: str | None = None,
    error_code: str | None = None,
) -> dict[str, Any]:
    """Structured empty detections payload for disabled/skipped/failed stages."""
    geo = None
    if isinstance(image, np.ndarray) and image.ndim == 3 and image.size:
        try:
            geo = _geometry_for(image, geometry)
        except Exception:
            geo = None
    elif isinstance(geometry, dict):
        try:
            geo = {
                "original_width": int(geometry.get("width") or 0),
                "original_height": int(geometry.get("height") or 0),
                "analysis_width": int(geometry.get("analysis_width") or 0),
                "analysis_height": int(geometry.get("analysis_height") or 0),
                "scale": float(geometry.get("scale") or 1.0),
                "scale_reported": float(geometry.get("scale") or 1.0),
            }
            if geo["original_width"] <= 0 or geo["original_height"] <= 0:
                geo = None
        except Exception:
            geo = None
    info = _STATE.get("readiness") or {}
    provenance = _provenance(
        status=status,
        runtime_version=info.get("runtime_version"),
        providers=info.get("providers"),
        artifact_file=info.get("artifact"),
        sha256=info.get("sha256"),
        artifact_size_bytes=info.get("artifact_size_bytes"),
        checks=info.get("checks") or {},
    )
    return _base_payload(
        status=status,
        geometry=geo,
        acceptance=CV_DETECTION_CONFIDENCE if acceptance is None else acceptance,
        provenance=provenance,
        error=error,
        error_code=error_code,
    )


def detect(
    image: "np.ndarray",
    *,
    geometry: dict[str, Any] | None = None,
    confidence: float | None = None,
) -> dict:
    """Run pinned YOLOX-Nano ONNX detection with full candidate accounting."""
    acceptance = CV_DETECTION_CONFIDENCE if confidence is None else float(confidence)
    acceptance = min(1.0, max(0.0, acceptance))
    if not isinstance(image, np.ndarray) or image.ndim != 3 or image.size == 0:
        return empty_result(
            None,
            geometry=geometry,
            status="failed",
            acceptance=acceptance,
            error="No valid decoded analysis image was provided for detection.",
            error_code="detector_invalid_image",
        )
    try:
        geo = _geometry_for(image, geometry)
    except Exception as exc:
        return empty_result(
            None,
            geometry=geometry,
            status="failed",
            acceptance=acceptance,
            error=f"{type(exc).__name__}: {str(exc)[:200]}",
            error_code="detector_invalid_geometry",
        )
    if image.shape[2] != 3:
        return empty_result(
            image,
            geometry=geometry,
            status="failed",
            acceptance=acceptance,
            error=f"Expected 3-channel BGR analysis image, got {image.shape[2]} channels.",
            error_code="detector_invalid_image",
        )

    ready = readiness()
    if not ready.get("ready"):
        info = ready
        provenance = _provenance(
            status=info.get("status", "failed"),
            runtime_version=info.get("runtime_version"),
            providers=info.get("providers"),
            artifact_file=info.get("artifact"),
            sha256=info.get("sha256"),
            artifact_size_bytes=info.get("artifact_size_bytes"),
            checks=info.get("checks") or {},
        )
        return _base_payload(
            status=info.get("status", "failed"),
            geometry=geo,
            acceptance=acceptance,
            provenance=provenance,
            error=info.get("error") or "Detector is not ready.",
            error_code=info.get("error_code") or "detector_not_ready",
        )

    started = time.perf_counter()
    try:
        with _INFER_LOCK:
            session = _STATE["session"]
            input_name = _STATE["input_name"]
            output_name = _STATE["output_name"]
            tensor, transform = _build_input(image)
            outputs = session.run([output_name], {input_name: tensor})
        if not outputs:
            raise ValueError("Model returned no outputs")
        out = _validate_output(outputs[0])
        result = _postprocess(out, transform, image, geo, acceptance, ready)
        result["timing_ms"] = {"total": round((time.perf_counter() - started) * 1000.0, 2)}
        return result
    except Exception as exc:
        return empty_result(
            image,
            geometry=geometry,
            status="failed",
            acceptance=acceptance,
            error=f"Detector inference failed: {type(exc).__name__}: {str(exc)[:200]}",
            error_code="detector_inference_failed",
        )


def _build_input(image: np.ndarray):
    height, width = image.shape[:2]
    ratio = min(INPUT_SIZE / height, INPUT_SIZE / width)
    new_w = max(1, int(width * ratio))
    new_h = max(1, int(height * ratio))
    new_w = min(new_w, INPUT_SIZE)
    new_h = min(new_h, INPUT_SIZE)
    canvas = np.ones((INPUT_SIZE, INPUT_SIZE, 3), dtype=np.float32) * 114.0
    resized = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_LINEAR).astype(
        np.float32
    )
    canvas[:new_h, :new_w] = resized
    tensor = np.ascontiguousarray(canvas.transpose(2, 0, 1)[None, ...], dtype=np.float32)
    transform = {
        "image_w": width,
        "image_h": height,
        "scale_x": new_w / width,
        "scale_y": new_h / height,
        "pad_x": 0.0,
        "pad_y": 0.0,
    }
    return tensor, transform


def _decode_candidates(
    out: np.ndarray, transform: dict[str, Any], floor: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[str]]:
    pred = out[0].astype(np.float32).copy()
    pred[:, :2] = (pred[:, :2] + _GRIDS) * _STRIDES
    pred[:, 2:4] = np.exp(np.clip(pred[:, 2:4], -10.0, 10.0)) * _STRIDES
    scores = pred[:, 4:5] * pred[:, 5:]
    class_ids = scores.argmax(1).astype(np.int64)
    confidences = scores.max(1)
    selected = np.where(confidences >= floor)[0]
    if len(selected) == 0:
        boxes = np.zeros((0, 4), dtype=np.float32)
    else:
        raw = pred[selected, :4]
        xyxy = np.stack(
            [
                raw[:, 0] - raw[:, 2] / 2.0,
                raw[:, 1] - raw[:, 3] / 2.0,
                raw[:, 0] + raw[:, 2] / 2.0,
                raw[:, 1] + raw[:, 3] / 2.0,
            ],
            axis=1,
        ).astype(np.float32)
        xyxy[:, [0, 2]] = (xyxy[:, [0, 2]] - transform["pad_x"]) / transform["scale_x"]
        xyxy[:, [1, 3]] = (xyxy[:, [1, 3]] - transform["pad_y"]) / transform["scale_y"]
        boxes = xyxy
    cids = class_ids[selected]
    names = [taxonomy.class_name_for_id(int(cid)) for cid in cids]
    return boxes, confidences[selected].astype(np.float32), cids, names


def _survivor_sort_key(record: dict[str, Any]):
    source_box = record["bbox_source_pixels_unrounded"]
    return (
        -round(float(record["confidence_raw"]), 4),
        int(record["class_id"]),
        round(float(source_box[0]), 2),
        round(float(source_box[1]), 2),
        round(float(source_box[2]), 2),
        round(float(source_box[3]), 2),
    )


def _output_item(record: dict[str, Any], detection_id: str, decision: str, reasons: list[str]) -> dict[str, Any]:
    source = record["bbox_source_pixels"]
    norm = record["bbox_normalized"]
    analysis = record["bbox_pixels"]
    return {
        "detection_id": detection_id,
        "class": record["class"],
        "class_id": int(record["class_id"]),
        "category_group": record["category_group"],
        "confidence": round(float(record["confidence_raw"]), 4),
        "bbox": {
            "x1": norm["x_min"],
            "y1": norm["y_min"],
            "x2": norm["x_max"],
            "y2": norm["y_max"],
        },
        "bbox_pixels": {
            "x1": analysis["x1"],
            "y1": analysis["y1"],
            "x2": analysis["x2"],
            "y2": analysis["y2"],
        },
        "bbox_normalized": dict(norm),
        "bbox_source_pixels": list(source),
        "centroid_source_pixels": list(record["centroid_source_pixels"]),
        "centroid_normalized": dict(record["centroid_normalized"]),
        "image_width": int(record["image_width"]),
        "image_height": int(record["image_height"]),
        "decision": decision,
        "filter_reasons": list(reasons),
    }


def _postprocess(
    out: np.ndarray,
    transform: dict[str, Any],
    image: np.ndarray,
    geo: dict[str, Any],
    acceptance: float,
    ready: dict[str, Any],
) -> dict[str, Any]:
    floor = float(CV_DETECTION_CANDIDATE_FLOOR)
    nms_iou = float(CV_DETECTION_NMS_IOU)
    boxes_analysis, scores, class_ids, class_names = _decode_candidates(
        out, transform, floor
    )
    raw_candidates = int(len(scores))
    below_floor = int(_RAW_SLOTS - raw_candidates)
    keep = _class_aware_nms(boxes_analysis, scores, class_ids, nms_iou)
    nms_output = len(keep)

    original_w = geo["original_width"]
    original_h = geo["original_height"]
    analysis_w = geo["analysis_width"]
    analysis_h = geo["analysis_height"]
    scale = geo["scale"]
    allowlist = {str(name).lower() for name in CV_DETECTION_CLASSES}
    denylist = {str(name).lower() for name in CV_DETECTION_CLASS_DENYLIST}

    survivors: list[dict[str, Any]] = []
    for raw_index in keep:
        analysis_box = boxes_analysis[raw_index]
        analysis_legacy = _clamp_bbox(
            (
                float(analysis_box[0]),
                float(analysis_box[1]),
                float(analysis_box[2]),
                float(analysis_box[3]),
            ),
            analysis_w,
            analysis_h,
        )
        source_raw = preprocess.to_source_bbox(
            float(analysis_box[0]),
            float(analysis_box[1]),
            float(analysis_box[2]),
            float(analysis_box[3]),
            scale,
        )
        source_box = _clamp_bbox(source_raw, original_w, original_h)
        x1, y1, x2, y2 = source_box
        width_px = max(0.0, x2 - x1)
        height_px = max(0.0, y2 - y1)

        cid = int(class_ids[raw_index])
        cname = class_names[raw_index]
        known_class = cname in taxonomy.COCO80_SET
        group = taxonomy.category_group(cname) if known_class else "other"
        confidence = float(scores[raw_index])

        reasons: list[str] = []
        if width_px <= 0.0 or height_px <= 0.0:
            reasons.append("degenerate_box")
        if confidence < acceptance:
            reasons.append("below_threshold")
        if min(width_px, height_px) < float(CV_DETECTION_MIN_SIZE_PX):
            reasons.append("below_min_size")
        class_filtered = bool(
            (allowlist and cname.lower() not in allowlist)
            or cname.lower() in denylist
        )
        if class_filtered:
            reasons.append("class_filtered")

        rounded_source = [round(float(value), 2) for value in source_box]
        normalized = {
            "x_min": round(x1 / original_w, 4),
            "y_min": round(y1 / original_h, 4),
            "x_max": round(x2 / original_w, 4),
            "y_max": round(y2 / original_h, 4),
        }
        centroid_x = round((rounded_source[0] + rounded_source[2]) / 2.0, 2)
        centroid_y = round((rounded_source[1] + rounded_source[3]) / 2.0, 2)
        centroid_normalized = {
            "x": round(centroid_x / original_w, 4),
            "y": round(centroid_y / original_h, 4),
        }
        analysis_pixels = {
            "x1": int(min(max(round(analysis_legacy[0]), 0), analysis_w)),
            "y1": int(min(max(round(analysis_legacy[1]), 0), analysis_h)),
            "x2": int(min(max(round(analysis_legacy[2]), 0), analysis_w)),
            "y2": int(min(max(round(analysis_legacy[3]), 0), analysis_h)),
        }
        survivors.append(
            {
                "class": cname,
                "class_id": cid,
                "category_group": group,
                "confidence_raw": confidence,
                "bbox_source_pixels_unrounded": source_box,
                "bbox_source_pixels": rounded_source,
                "bbox_normalized": normalized,
                "bbox_pixels": analysis_pixels,
                "centroid_source_pixels": [centroid_x, centroid_y],
                "centroid_normalized": centroid_normalized,
                "image_width": original_w,
                "image_height": original_h,
                "filter_reasons": reasons,
            }
        )

    survivors.sort(key=_survivor_sort_key)
    accepted: list[dict[str, Any]] = []
    filtered: list[dict[str, Any]] = []
    for record in survivors:
        if record["filter_reasons"]:
            filtered.append(record)
        else:
            accepted.append(record)

    truncated = 0
    max_detections = int(CV_DETECTION_MAX_DETECTIONS)
    if len(accepted) > max_detections:
        overflow = accepted[max_detections:]
        accepted = accepted[:max_detections]
        for record in overflow:
            record["filter_reasons"] = list(record["filter_reasons"]) + [
                "truncated_by_max_detections"
            ]
            filtered.append(record)
            truncated += 1
    filtered.sort(key=_survivor_sort_key)

    accepted_output: list[dict[str, Any]] = []
    for index, record in enumerate(accepted, start=1):
        accepted_output.append(
            _output_item(record, f"det_{index:04d}", "accepted", [])
        )
    filtered_output: list[dict[str, Any]] = []
    for offset, record in enumerate(filtered, start=1):
        filtered_output.append(
            _output_item(
                record,
                f"det_{len(accepted) + offset:04d}",
                "filtered",
                record["filter_reasons"],
            )
        )

    reason_counts: dict[str, int] = {}
    for record in filtered:
        for reason in record["filter_reasons"]:
            reason_counts[reason] = reason_counts.get(reason, 0) + 1

    by_group: dict[str, int] = {}
    for group in taxonomy.GROUP_ORDER:
        count = sum(1 for item in accepted_output if item["category_group"] == group)
        if count:
            by_group[group] = count
    person_count = sum(1 for item in accepted_output if item["class"] == "person")

    info = ready
    provenance = _provenance(
        status="ready",
        runtime_version=info.get("runtime_version"),
        providers=info.get("providers"),
        artifact_file=info.get("artifact"),
        sha256=info.get("sha256"),
        artifact_size_bytes=info.get("artifact_size_bytes"),
        checks=info.get("checks") or {},
    )
    provenance["nms_iou"] = round(nms_iou, 4)
    payload = _base_payload(
        status="ok",
        geometry=geo,
        acceptance=acceptance,
        provenance=provenance,
    )
    payload.update(
        {
            "detections": accepted_output,
            "filtered_detections": filtered_output,
            "counts": {
                "total": len(accepted_output),
                "person": person_count,
                "candidates": nms_output,
                "filtered": len(filtered_output),
                "truncated": truncated,
                "by_group": by_group,
            },
            "accounting": {
                "model_raw_slots": _RAW_SLOTS,
                "below_candidate_floor": below_floor,
                "model_candidates": raw_candidates,
                "nms_input": raw_candidates,
                "nms_output": nms_output,
                "nms_suppressed": raw_candidates - nms_output,
                "application_evaluated": nms_output,
                "application_accepted": len(accepted_output),
                "application_filtered": len(filtered_output),
                "truncated": truncated,
                "filtered_by_reason": reason_counts,
            },
        }
    )
    return payload
