import time
from typing import Any

from app.config import (
    CV_ANALYSIS_CACHE_TTL_SECONDS,
    CV_CLASSIFICATION_ENABLED,
    CV_CLASSIFICATION_MIN_CONFIDENCE,
    CV_DEVICE,
    CV_DETECTION_CONFIDENCE,
    CV_DETECTION_ENABLED,
    CV_ENABLED,
    CV_IMAGE_MAX_DIMENSION,
    CV_INFERENCE_IMAGE_SIZE,
    CV_PIPELINE_VERSION,
    CV_PROCESSING_TIMEOUT_SECONDS,
    CV_SEGMENTATION_CONFIDENCE,
    DEPTH_ESTIMATION_ENABLED,
    MEDIAPIPE_ENABLED,
    OCR_MIN_CONFIDENCE,
    OCR_ENABLED,
    SEGMENTATION_ENABLED,
)
from app.services.cv import (
    asset_role,
    classifier,
    depth,
    detector,
    landmarks,
    ocr,
    opencv_analyzer,
    registry,
    segmentation,
    spatial,
    taxonomy,
)
from app.services.cv import device as device_manager


def _error(exc: Exception) -> str:
    return f"{exc.__class__.__name__}: {str(exc)[:240]}"


def _expired(deadline: float) -> bool:
    return time.monotonic() >= deadline


def _timed_out(deadline: float, label: str) -> dict[str, Any]:
    return {
        "status": "skipped",
        "error": (
            f"Processing deadline of {CV_PROCESSING_TIMEOUT_SECONDS:.0f}s reached "
            f"before {label} analysis."
        ),
    }


class VisualIntelligenceEngine:
    """Single entry point for local visual evidence extraction.

    Module implementations stay in their own files. This class owns the
    ordering, degradation rules, timeout budget and provenance metadata.
    """

    def capabilities(self) -> dict[str, Any]:
        modules = registry.snapshot()
        return {
            "validation": {"implemented": True, "module": "preprocess"},
            "preprocessing": {"implemented": True, "module": "preprocess"},
            "classification": {
                "implemented": True,
                "available": modules["classification"]["availability"],
                "module": "classification",
                "asset_role": {"implemented": True, "module": "asset_role"},
            },
            "object_detection": {
                "implemented": True,
                "available": modules["yolo"]["availability"],
                "module": "yolo",
                "model": {
                    "id": modules["yolo"].get("model"),
                    "version": modules["yolo"].get("model_version"),
                    "framework": modules["yolo"].get("framework"),
                    "license": modules["yolo"].get("license"),
                    "source": modules["yolo"].get("source"),
                    "sha256": modules["yolo"].get("sha256"),
                },
                "coordinate_space": taxonomy.CANONICAL_COORDINATE_SPACE,
                "bbox_format": list(taxonomy.BBOX_FORMAT),
                "class_coverage": taxonomy.class_coverage(),
                "identity_scope": taxonomy.IDENTITY_SCOPE,
            },
            "instance_segmentation": {
                "implemented": True,
                "available": modules["segmentation"]["availability"],
                "module": "segmentation",
            },
            "ocr": {
                "implemented": True,
                "available": modules["ocr"]["availability"],
                "module": "ocr",
            },
            "landmarks": {
                "implemented": True,
                "available": modules["mediapipe"]["availability"],
                "module": "mediapipe",
            },
            "depth": {"implemented": False, "planned": "feature"},
            "tracking": {"implemented": False, "planned": "M6"},
            "embeddings": {"implemented": False, "planned": "M7"},
        }

    def status(self, *, refresh: bool = False) -> dict[str, Any]:
        modules = registry.snapshot(refresh=refresh)
        return {
            "enabled": CV_ENABLED,
            "pipeline_version": CV_PIPELINE_VERSION,
            "device": CV_DEVICE,
            "device_detail": device_manager.status(refresh=refresh),
            "modules": {
                module_id: modules[module_id]["legacy"]
                for module_id in registry.MODULE_ORDER
            },
            "module_details": {
                module_id: modules[module_id]
                for module_id in registry.MODULE_ORDER
            },
            "capabilities": self.capabilities(),
            "preprocessing": {
                "max_dimension": CV_IMAGE_MAX_DIMENSION,
                "timeout_seconds": CV_PROCESSING_TIMEOUT_SECONDS,
                "inference_image_size": CV_INFERENCE_IMAGE_SIZE,
                "confidence": {
                    "detection": CV_DETECTION_CONFIDENCE,
                    "segmentation": CV_SEGMENTATION_CONFIDENCE,
                    "ocr_min": OCR_MIN_CONFIDENCE,
                    "classification_min": CV_CLASSIFICATION_MIN_CONFIDENCE,
                },
            },
        }

    def analyze(self, data: bytes, *, context: dict[str, Any] | None = None) -> dict[str, Any]:
        """Run every enabled local module over one image and return evidence.

        ``context`` carries upload metadata (source, category, mime_type) used
        by asset-role classification; it never influences visual-content
        classification and image pixels never influence the asset role.
        """
        started = time.perf_counter()
        deadline = started + CV_PROCESSING_TIMEOUT_SECONDS
        device_detail = device_manager.status()
        role = asset_role.classify(context)
        base = opencv_analyzer.load(data, max_dimension=CV_IMAGE_MAX_DIMENSION)
        if base.get("status") != "ok":
            return {
                "status": "failed",
                "error": base.get("error") or "OpenCV could not read the image.",
                "error_code": base.get("error_code"),
                "preprocessing": base.get("preprocessing"),
                "asset_role": role,
                "classification": {
                    "status": "skipped",
                    "error": "Image decoding failed; no content classification ran.",
                    "labels": [],
                    "confident_labels": [],
                    "uncertain_labels": [],
                },
                "engine": {
                    "pipeline_version": CV_PIPELINE_VERSION,
                    "device": device_detail["selected"],
                    "device_preference": CV_DEVICE,
                    "modules": {"opencv": base.get("status", "failed")},
                    "timeout_seconds": CV_PROCESSING_TIMEOUT_SECONDS,
                },
                "duration_ms": int((time.perf_counter() - started) * 1000),
                "cache_ttl_seconds": CV_ANALYSIS_CACHE_TTL_SECONDS,
            }

        image = base["image"]
        geometry = base["geometry"]
        evidence: dict[str, Any] = {
            "status": "ok",
            "engine": {
                "pipeline_version": CV_PIPELINE_VERSION,
                "device": device_detail["selected"],
                "device_preference": CV_DEVICE,
                "modules": {"opencv": "ok"},
                "timeout_seconds": CV_PROCESSING_TIMEOUT_SECONDS,
            },
            "image": geometry,
            "preprocessing": base.get("preprocessing"),
            "quality": base["quality"],
            "colors": base["colors"],
            "asset_role": role,
        }

        detection_result: dict[str, Any]
        if not CV_DETECTION_ENABLED:
            detection_result = detector.empty_result(
                image, geometry=geometry, status="disabled"
            )
        elif _expired(deadline):
            timeout = _timed_out(deadline, "object detection")
            detection_result = detector.empty_result(
                image,
                geometry=geometry,
                status=timeout["status"],
                error=timeout["error"],
                error_code="detector_timeout",
            )
        else:
            try:
                detection_result = detector.detect(image, geometry=geometry)
            except Exception as exc:  # detector failures are isolated to this stage
                detection_result = detector.empty_result(
                    image,
                    geometry=geometry,
                    status="failed",
                    error=_error(exc),
                    error_code="detector_exception",
                )
        evidence["detections"] = detection_result
        evidence["engine"]["modules"]["yolo"] = detection_result.get("status", "failed")

        detections = detection_result.get("detections") or []
        evidence["spatial"] = spatial.build(
            detections, geometry["width"], geometry["height"], depth=depth.status()
        )

        if not CV_CLASSIFICATION_ENABLED:
            evidence["classification"] = {
                "status": "disabled",
                "note": "Content classification is disabled by configuration.",
                "labels": [],
                "confident_labels": [],
                "uncertain_labels": [],
            }
        elif _expired(deadline):
            evidence["classification"] = {
                **_timed_out(deadline, "content classification"),
                "labels": [],
                "confident_labels": [],
                "uncertain_labels": [],
            }
        else:
            classifier_verified_before = classifier.verified()
            try:
                evidence["classification"] = classifier.classify(
                    image, detection=detection_result
                )
            except Exception as exc:  # keep analysis alive if classification breaks
                evidence["classification"] = {
                    "status": "failed",
                    "error": _error(exc),
                    "labels": [],
                    "confident_labels": [],
                    "uncertain_labels": [],
                }
            if not classifier_verified_before and classifier.verified():
                registry.invalidate()
        evidence["engine"]["modules"]["classification"] = evidence["classification"].get(
            "status", "failed"
        )

        if not SEGMENTATION_ENABLED:
            evidence["segmentation"] = {"status": "disabled"}
        elif _expired(deadline):
            evidence["segmentation"] = _timed_out(deadline, "segmentation")
        else:
            try:
                evidence["segmentation"] = segmentation.segment(image)
            except Exception as exc:
                evidence["segmentation"] = {"status": "failed", "error": _error(exc)}
        evidence["engine"]["modules"]["segmentation"] = evidence["segmentation"].get(
            "status"
        )

        if not OCR_ENABLED:
            evidence["ocr"] = {"status": "disabled", "lines": []}
        elif _expired(deadline):
            evidence["ocr"] = {**_timed_out(deadline, "OCR"), "lines": []}
        else:
            try:
                evidence["ocr"] = ocr.extract(image)
            except Exception as exc:
                evidence["ocr"] = {"status": "failed", "error": _error(exc), "lines": []}
        evidence["engine"]["modules"]["ocr"] = evidence["ocr"].get("status")

        if not MEDIAPIPE_ENABLED:
            evidence["landmarks"] = {"status": "disabled"}
        elif _expired(deadline):
            evidence["landmarks"] = _timed_out(deadline, "landmark")
        else:
            try:
                evidence["landmarks"] = landmarks.extract(image)
            except Exception as exc:
                evidence["landmarks"] = {"status": "failed", "error": _error(exc)}
        evidence["engine"]["modules"]["landmarks"] = evidence["landmarks"].get(
            "status"
        )

        if not DEPTH_ESTIMATION_ENABLED:
            evidence["depth"] = {"status": "disabled"}
        elif _expired(deadline):
            evidence["depth"] = _timed_out(deadline, "depth")
        else:
            try:
                evidence["depth"] = depth.estimate(image)
            except Exception as exc:
                evidence["depth"] = {"status": "failed", "error": _error(exc)}

        evidence["duration_ms"] = int((time.perf_counter() - started) * 1000)
        evidence["cache_ttl_seconds"] = CV_ANALYSIS_CACHE_TTL_SECONDS
        return evidence


engine = VisualIntelligenceEngine()

# Compatibility wrappers for existing call sites.
analyze_image = engine.analyze
engine_status = engine.status
