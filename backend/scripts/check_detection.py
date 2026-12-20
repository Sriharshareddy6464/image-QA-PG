"""M3.2 local detection contract checks.

Direct mode (inside the backend container):

    python scripts/check_detection.py

HTTP mode (also verifies health compatibility and Query evidence persistence):

    python scripts/check_detection.py --base-url http://127.0.0.1:8000

The script uses the pinned local YOLOX-Nano ONNX artifact and CPU ONNX
Runtime only. It never calls external APIs and never downloads weights.
Failure-isolation checks monkeypatch in-process seams on temporary artifacts
and fake runtimes; they do not modify the real artifact or configuration.
"""

import argparse
import asyncio
import hashlib
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import numpy as np

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None

from app.config import (
    CV_DETECTION_ARTIFACT,
    CV_DETECTION_ARTIFACT_SIZE_BYTES,
    CV_DETECTION_CONFIDENCE,
    CV_DETECTION_LICENSE,
    CV_DETECTION_MODEL_ID,
    CV_DETECTION_MODEL_VERSION,
    CV_DETECTION_SHA256,
    CV_DETECTION_SOURCE,
    CV_IMAGE_MAX_DIMENSION,
    CV_PIPELINE_VERSION,
    DEPTH_ESTIMATION_ENABLED,
    SEGMENTATION_ENABLED,
)
from app.services.cv import (
    asset_role,
    classifier,
    detector,
    engine as cv_engine,
    preprocess,
    registry,
    taxonomy,
)

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "detection"
LEGACY_MODULES = {"opencv", "yolo", "segmentation", "classification", "ocr", "mediapipe", "depth"}
LEGACY_MODULE_VALUES = {"ready", "unavailable", "disabled", "failed"}
CHECK_KEYS = (
    "artifact_exists",
    "artifact_size",
    "artifact_checksum",
    "runtime_import",
    "model_initialized",
    "inference_success",
)
ITEM_KEYS = {
    "detection_id",
    "class",
    "class_id",
    "category_group",
    "confidence",
    "bbox",
    "bbox_pixels",
    "bbox_normalized",
    "bbox_source_pixels",
    "centroid_source_pixels",
    "centroid_normalized",
    "image_width",
    "image_height",
    "decision",
    "filter_reasons",
}
FORBIDDEN_TOKENS = ("character", "identity", "name", "face", "embedding", "track", "recogni")
ALLOWED_REASONS = {
    "degenerate_box",
    "below_threshold",
    "below_min_size",
    "class_filtered",
    "truncated_by_max_detections",
}
M2_SECTIONS = (
    "status",
    "engine",
    "image",
    "preprocessing",
    "quality",
    "colors",
    "asset_role",
    "detections",
    "spatial",
    "classification",
    "segmentation",
    "ocr",
    "landmarks",
    "depth",
    "duration_ms",
    "cache_ttl_seconds",
)


class Runner:
    def __init__(self) -> None:
        self.failures = 0
        self.skips = 0

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        print(f"{'PASS' if ok else 'FAIL'}  {name}{f' — {detail}' if detail else ''}")
        if not ok:
            self.failures += 1

    def skip(self, name: str, reason: str) -> None:
        print(f"SKIP  {name} — {reason}")
        self.skips += 1


@contextmanager
def patched(obj, **values):
    old = {key: getattr(obj, key) for key in values}
    for key, value in values.items():
        setattr(obj, key, value)
    try:
        yield
    finally:
        for key, value in old.items():
            setattr(obj, key, value)


def reset_detector_state() -> None:
    detector.reset()
    registry.invalidate()


def jpeg_with_exif_orientation(image: np.ndarray, orientation: int = 6) -> bytes:
    """JPEG-encode ``image`` and inject an EXIF orientation tag into APP1."""
    ok, buffer = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    if not ok:
        raise SystemExit("Could not encode the EXIF fixture.")
    data = buffer.tobytes()
    exif = (
        b"Exif\x00\x00II\x2a\x00\x08\x00\x00\x00\x01\x00"
        b"\x12\x01\x03\x00\x01\x00\x00\x00" + bytes([orientation]) + b"\x00\x00\x00"
        b"\x00\x00\x00\x00"
    )
    app1 = b"\xff\xe1" + (len(exif) + 2).to_bytes(2, "big") + exif
    return data[:2] + app1 + data[2:]


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and np.isfinite(value)


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_payload(
    runner: Runner,
    label: str,
    payload: dict,
    *,
    original_dims: tuple[int, int] | None = None,
    analysis_dims: tuple[int, int] | None = None,
) -> None:
    if not isinstance(payload, dict):
        runner.check(f"{label}: detection payload is a dict", False)
        return
    prefix = f"{label}: "

    legacy_keys = {"status", "model", "device", "threshold", "coordinate_space", "analysis_size", "detections", "counts", "note"}
    extended_keys = {
        "model_provenance",
        "thresholds",
        "canonical_coordinate_space",
        "bbox_format",
        "image",
        "scale",
        "coordinate_note",
        "filtered_detections",
        "class_coverage",
        "identity_scope",
        "limitations",
        "detection_id_scheme",
    }
    missing = sorted((legacy_keys | extended_keys) - set(payload))
    runner.check(prefix + "legacy and extended detection keys present", not missing, ", ".join(missing) or payload.get("status", ""))

    prov = payload.get("model_provenance") or {}
    status_ok = payload.get("status") == "ok"
    prov_ok = (
        prov.get("id") == CV_DETECTION_MODEL_ID
        and prov.get("version") == CV_DETECTION_MODEL_VERSION
        and prov.get("framework") == "onnxruntime"
        and prov.get("device") == "cpu"
        and prov.get("license") == CV_DETECTION_LICENSE
        and prov.get("source") == CV_DETECTION_SOURCE
        and prov.get("sha256_expected") == CV_DETECTION_SHA256
        and (
            str(prov.get("sha256", "")).lower() == CV_DETECTION_SHA256
            if status_ok
            else bool(prov.get("sha256"))
        )
        and (
            prov.get("artifact_size_bytes") == CV_DETECTION_ARTIFACT_SIZE_BYTES
            if status_ok
            else True
        )
        and prov.get("input_size") == [416, 416]
        and prov.get("class_space") == "COCO-80"
        and prov.get("nms_required_by_architecture") is True
        and "nms" in str(prov.get("nms", "")).lower()
        and prov.get("bbox_format") == ["x_min", "y_min", "x_max", "y_max"]
        and prov.get("coordinate_space") == "source_image_pixels"
        and prov.get("stage_version") == "1.0"
        and bool(prov.get("framework_version") or payload.get("status") != "ok")
        and bool(prov.get("preprocessing"))
    )
    runner.check(prefix + "model provenance records version, runtime, SHA-256, license and source", prov_ok, f"{prov.get('id')} · {prov.get('framework')} {prov.get('framework_version')}")

    checks = prov.get("checks") or {}
    if payload.get("status") == "ok":
        checks_ok = (
            prov.get("readiness") == "ready"
            and all((checks.get(key) or {}).get("ok") is True for key in CHECK_KEYS)
        )
        runner.check(prefix + "readiness required artifact, runtime, init and warmup checks", checks_ok, ", ".join(sorted(checks)))

    runner.check(
        prefix + "coordinates and legacy fields are declared",
        payload.get("coordinate_space") == "analysis_image_pixels"
        and payload.get("canonical_coordinate_space") == "source_image_pixels"
        and payload.get("bbox_format") == ["x_min", "y_min", "x_max", "y_max"]
        and isinstance(payload.get("analysis_size"), dict)
        and isinstance(payload.get("image"), dict)
        and _is_number(payload.get("scale"))
        and bool(payload.get("detection_id_scheme"))
        and "EXIF orientation" in str(payload.get("coordinate_note", "")),
    )

    coverage = payload.get("class_coverage") or {}
    coverage_ok = (
        set(coverage) == set(taxonomy.COCO80) | set(taxonomy.UNSUPPORTED_CLASSES)
        and all(coverage.get(name) == "supported" for name in taxonomy.COCO80)
        and all(coverage.get(name) == "unsupported" for name in taxonomy.UNSUPPORTED_CLASSES)
    )
    runner.check(
        prefix + "door, window and building stay explicitly unsupported",
        coverage_ok,
        ", ".join(f"{name}={coverage.get(name)}" for name in taxonomy.UNSUPPORTED_CLASSES),
    )
    identity_text = f"{payload.get('identity_scope', '')} {payload.get('note', '')} {payload.get('limitations', '')}".lower()
    runner.check(
        prefix + "identity boundary and small-object limitation notes present",
        "no character identity" in str(payload.get("identity_scope", "")).lower()
        and "does not establish character identity" in str(payload.get("note", "")).lower()
        and "not proof of absence" in str(payload.get("limitations", "")).lower()
        and "identity" in identity_text,
    )

    thresholds = payload.get("thresholds") or {}
    threshold_ok = (
        _is_number(thresholds.get("acceptance_confidence"))
        and thresholds.get("acceptance_confidence") == payload.get("threshold")
        and _is_number(thresholds.get("candidate_floor"))
        and thresholds.get("candidate_floor") <= thresholds.get("acceptance_confidence")
        and _is_int(thresholds.get("min_size_px"))
        and isinstance(thresholds.get("classes"), list)
        and isinstance(thresholds.get("denylisted_classes"), list)
        and _is_number(thresholds.get("nms_iou"))
        and _is_number(prov.get("nms_iou"))
        and thresholds.get("nms_iou") == prov.get("nms_iou")
        and _is_int(thresholds.get("max_detections"))
    )
    runner.check(prefix + "thresholds and NMS configuration recorded", threshold_ok, str(thresholds))

    image = payload.get("image") or {}
    analysis_size = payload.get("analysis_size") or {}
    dims_ok = True
    detail_dims = ""
    if original_dims is not None:
        dims_ok = dims_ok and (image.get("width"), image.get("height")) == tuple(original_dims)
        detail_dims = f"image={image.get('width')}x{image.get('height')}"
    if analysis_dims is not None:
        dims_ok = dims_ok and (analysis_size.get("width"), analysis_size.get("height")) == tuple(analysis_dims)
        detail_dims += f" analysis={analysis_size.get('width')}x{analysis_size.get('height')}"
    runner.check(prefix + "original and analysis dimensions recorded", dims_ok, detail_dims.strip())

    accepted = payload.get("detections")
    filtered = payload.get("filtered_detections")
    if not isinstance(accepted, list) or not isinstance(filtered, list):
        runner.check(prefix + "detection lists are present", False)
        return

    if payload.get("status") != "ok":
        counts = payload.get("counts") or {}
        needs_error = payload.get("status") != "disabled"
        failure_ok = (
            (not needs_error or (payload.get("error") and bool(payload.get("error_code"))))
            and not accepted
            and not filtered
            and counts.get("total") == 0
            and counts.get("person") == 0
            and counts.get("candidates") == 0
            and counts.get("filtered") == 0
            and counts.get("truncated") == 0
            and counts.get("by_group") == {}
        )
        runner.check(prefix + "non-ok payload is structured with zero counts", bool(failure_ok), str(payload.get("error_code")))
        return

    accepted = accepted or []
    filtered = filtered or []
    image_w = int(image.get("width") or 0)
    image_h = int(image.get("height") or 0)
    analysis_w = int(analysis_size.get("width") or 0)
    analysis_h = int(analysis_size.get("height") or 0)
    scale = float(payload.get("scale") or 1.0)
    acceptance = float(payload.get("threshold") or 0.0)
    min_size = float(thresholds.get("min_size_px") or 0)
    allow = {str(name).lower() for name in (thresholds.get("classes") or [])}
    deny = {str(name).lower() for name in (thresholds.get("denylisted_classes") or [])}

    schema_errors: list[str] = []
    coord_errors: list[str] = []
    filter_errors: list[str] = []
    order_errors: list[str] = []

    def check_item(item: dict, bucket: str) -> None:
        if not isinstance(item, dict):
            schema_errors.append(f"{bucket}: non-dict item")
            return
        tag = f"{bucket}:{item.get('detection_id', '?')}"
        missing_item = ITEM_KEYS - set(item)
        if missing_item:
            schema_errors.append(f"{tag} missing {sorted(missing_item)}")
        forbidden = [
            key
            for key in item
            if any(token in str(key).lower() for token in FORBIDDEN_TOKENS)
        ]
        if forbidden:
            schema_errors.append(f"{tag} forbidden keys {forbidden}")
        cid = item.get("class_id")
        cname = item.get("class")
        if not _is_int(cid) or not (0 <= cid < len(taxonomy.COCO80)) or taxonomy.COCO80[cid] != cname:
            schema_errors.append(f"{tag} class/class_id mismatch ({cname}, {cid})")
        if item.get("category_group") != taxonomy.category_group(str(cname)):
            schema_errors.append(f"{tag} category_group mismatch {item.get('category_group')}")
        conf = item.get("confidence")
        if not _is_number(conf) or not (0.0 <= float(conf) <= 1.0) or abs(round(float(conf), 4) - float(conf)) > 1e-9:
            schema_errors.append(f"{tag} invalid confidence {conf}")
        if item.get("image_width") != image_w or item.get("image_height") != image_h:
            schema_errors.append(f"{tag} image size mismatch")
        decision = item.get("decision")
        reasons = item.get("filter_reasons")
        if decision != bucket or not isinstance(reasons, list):
            schema_errors.append(f"{tag} decision/reasons mismatch")
            return
        if any(reason not in ALLOWED_REASONS for reason in reasons):
            schema_errors.append(f"{tag} unknown filter reasons {reasons}")
        if bucket == "accepted" and reasons:
            schema_errors.append(f"{tag} accepted item has reasons {reasons}")
        if bucket == "filtered" and not reasons:
            schema_errors.append(f"{tag} filtered item has no reason")

        source = item.get("bbox_source_pixels")
        norm = item.get("bbox_normalized")
        legacy_norm = item.get("bbox")
        pixels = item.get("bbox_pixels")
        centroid = item.get("centroid_source_pixels")
        centroid_norm = item.get("centroid_normalized")
        if (
            not isinstance(source, list)
            or len(source) != 4
            or not all(_is_number(value) for value in source)
            or not isinstance(norm, dict)
            or not isinstance(legacy_norm, dict)
            or not isinstance(pixels, dict)
            or not isinstance(centroid, list)
            or len(centroid) != 2
            or not all(_is_number(value) for value in centroid)
            or not isinstance(centroid_norm, dict)
        ):
            schema_errors.append(f"{tag} coordinate fields malformed")
            return
        sx1, sy1, sx2, sy2 = [float(value) for value in source]
        if not (
            0.0 <= sx1 <= sx2 <= image_w
            and 0.0 <= sy1 <= sy2 <= image_h
        ):
            coord_errors.append(f"{tag} source box out of bounds {source}")
        for key, norm_key, expected, extent in zip(
            ("x1", "y1", "x2", "y2"),
            ("x_min", "y_min", "x_max", "y_max"),
            (sx1, sy1, sx2, sy2),
            (image_w, image_h, image_w, image_h),
        ):
            if abs(float(norm.get(norm_key, -99)) - round(expected / extent, 4)) > 2e-4 or abs(
                float(legacy_norm.get(key, -99)) - float(norm.get(norm_key, -99))
            ) > 1e-9:
                coord_errors.append(f"{tag} bbox/bbox_normalized mismatch")
                break
        expected_centroid = [round((sx1 + sx2) / 2.0, 2), round((sy1 + sy2) / 2.0, 2)]
        if abs(centroid[0] - expected_centroid[0]) > 0.011 or abs(centroid[1] - expected_centroid[1]) > 0.011:
            coord_errors.append(f"{tag} centroid mismatch {centroid} != {expected_centroid}")
        if abs(float(centroid_norm.get("x", -99)) - round(expected_centroid[0] / image_w, 4)) > 1e-4 or abs(
            float(centroid_norm.get("y", -99)) - round(expected_centroid[1] / image_h, 4)
        ) > 1e-4:
            coord_errors.append(f"{tag} normalized centroid mismatch")
        pixel_values = [pixels.get(key) for key in ("x1", "y1", "x2", "y2")]
        if not all(_is_int(value) for value in pixel_values):
            coord_errors.append(f"{tag} legacy bbox_pixels not ints {pixel_values}")
        else:
            px1, py1, px2, py2 = pixel_values
            if not (0 <= px1 <= px2 <= analysis_w and 0 <= py1 <= py2 <= analysis_h):
                coord_errors.append(f"{tag} legacy bbox_pixels out of analysis bounds {pixel_values}")
            tolerance = 2.0 / max(scale, 0.1) + 0.05
            for source_value, pixel_value in zip((sx1, sy1, sx2, sy2), (px1, py1, px2, py2)):
                if abs(source_value - pixel_value / scale) > tolerance:
                    coord_errors.append(f"{tag} legacy pixel mapping drift {source_value} vs {pixel_value}/{scale}")
                    break

        min_side = min(sx2 - sx1, sy2 - sy1)
        class_lower = str(cname).lower()
        excluded = bool((allow and class_lower not in allow) or class_lower in deny)
        if bucket == "accepted":
            if float(conf) + 1e-4 < acceptance:
                filter_errors.append(f"{tag} accepted below confidence {conf}")
            if min_side + 0.02 < min_size:
                filter_errors.append(f"{tag} accepted below min size {min_side}")
            if excluded:
                filter_errors.append(f"{tag} accepted excluded class {cname}")
        else:
            if float(conf) < acceptance and "below_threshold" not in reasons:
                filter_errors.append(f"{tag} below threshold without reason")
            if "below_threshold" in reasons and float(conf) > acceptance + 1e-4:
                filter_errors.append(f"{tag} below_threshold reason on high confidence {conf}")
            if min_side < min_size - 0.01 and "below_min_size" not in reasons:
                filter_errors.append(f"{tag} below min size without reason")
            if "below_min_size" in reasons and min_side > min_size + 0.02:
                filter_errors.append(f"{tag} below_min_size reason on large box {min_side}")
            if excluded and "class_filtered" not in reasons:
                filter_errors.append(f"{tag} excluded class missing class_filtered")
            if "class_filtered" in reasons and not excluded:
                filter_errors.append(f"{tag} class_filtered reason on allowed class {cname}")

    for item in accepted:
        check_item(item, "accepted")
    for item in filtered:
        check_item(item, "filtered")

    runner.check(prefix + "detection item schema and identity boundary", not schema_errors, "; ".join(schema_errors[:2]))
    runner.check(prefix + "source, normalized, centroid and legacy coordinate consistency", not coord_errors, "; ".join(coord_errors[:2]))
    runner.check(prefix + "confidence, min-size and class filter semantics", not filter_errors, "; ".join(filter_errors[:2]))

    combined = accepted + filtered
    expected_ids = [f"det_{index:04d}" for index in range(1, len(combined) + 1)]
    actual_ids = [item.get("detection_id") for item in combined]
    if actual_ids != expected_ids or len(set(actual_ids)) != len(actual_ids):
        order_errors.append("IDs are not sequential/unique in accepted-then-filtered order")

    def sort_key(item: dict):
        source = item.get("bbox_source_pixels") or [0, 0, 0, 0]
        return (
            -float(item.get("confidence") or 0.0),
            int(item.get("class_id") or 0),
            round(float(source[0]), 2),
            round(float(source[1]), 2),
            round(float(source[2]), 2),
            round(float(source[3]), 2),
        )

    for bucket in (accepted, filtered):
        keys = [sort_key(item) for item in bucket]
        if keys != sorted(keys):
            order_errors.append("bucket is not deterministically sorted")
    runner.check(prefix + "deterministic IDs and ordering", not order_errors, "; ".join(order_errors))

    counts = payload.get("counts") or {}
    accepted_person = sum(1 for item in accepted if item.get("class") == "person")
    expected_by_group: dict[str, int] = {}
    for group in taxonomy.GROUP_ORDER:
        value = sum(1 for item in accepted if item.get("category_group") == group)
        if value:
            expected_by_group[group] = value
    counts_ok = (
        counts.get("total") == len(accepted)
        and counts.get("person") == accepted_person
        and counts.get("filtered") == len(filtered)
        and counts.get("candidates") == len(accepted) + len(filtered)
        and counts.get("by_group") == expected_by_group
        and sum(expected_by_group.values()) == len(accepted)
        and _is_int(counts.get("truncated"))
    )
    runner.check(prefix + "counts derive from accepted detections only", counts_ok, str(counts))

    acct = payload.get("accounting") or {}
    reason_counts: dict[str, int] = {}
    for item in filtered:
        for reason in item.get("filter_reasons", []):
            reason_counts[reason] = reason_counts.get(reason, 0) + 1
    truncated_items = sum(
        1 for item in filtered if "truncated_by_max_detections" in item.get("filter_reasons", [])
    )
    acct_ok = (
        acct.get("model_raw_slots") == detector._RAW_SLOTS == 3549
        and acct.get("below_candidate_floor", -1) + acct.get("model_candidates", -1) == detector._RAW_SLOTS
        and acct.get("nms_input") == acct.get("model_candidates")
        and acct.get("nms_suppressed") == acct.get("nms_input", 0) - acct.get("nms_output", 0)
        and acct.get("nms_output") == len(accepted) + len(filtered)
        and acct.get("application_evaluated") == acct.get("nms_output")
        and acct.get("application_accepted") == len(accepted)
        and acct.get("application_filtered") == len(filtered)
        and acct.get("truncated") == counts.get("truncated") == truncated_items
        and acct.get("filtered_by_reason") == reason_counts
        and len(accepted) <= int(thresholds.get("max_detections") or 0)
    )
    runner.check(
        prefix + "candidate, NMS and application accounting reconcile",
        acct_ok,
        f"raw={acct.get('model_raw_slots')} candidates={acct.get('model_candidates')} nms={acct.get('nms_suppressed')} accepted={acct.get('application_accepted')} filtered={acct.get('application_filtered')}",
    )


def readiness_checks(runner: Runner) -> dict:
    reset_detector_state()
    info = detector.readiness(refresh=True)
    ready = bool(info.get("ready"))
    path = detector.artifact_path()
    checks = info.get("checks") or {}
    runner.check(
        "pinned detector artifact is verified locally",
        ready
        and path.is_file()
        and path.stat().st_size == CV_DETECTION_ARTIFACT_SIZE_BYTES
        and detector.sha256_of(path) == CV_DETECTION_SHA256
        and info.get("sha256") == CV_DETECTION_SHA256
        and info.get("artifact_size_bytes") == CV_DETECTION_ARTIFACT_SIZE_BYTES,
        f"{path.name} · {CV_DETECTION_ARTIFACT_SIZE_BYTES} bytes",
    )
    runner.check(
        "runtime version and CPU provider recorded",
        info.get("status") == "ready"
        and bool(info.get("runtime_version"))
        and info.get("providers") == ["CPUExecutionProvider"],
        f"onnxruntime {info.get('runtime_version')}",
    )
    runner.check(
        "initialization and warmup inference succeeded before ready",
        all((checks.get(key) or {}).get("ok") is True for key in CHECK_KEYS)
        and detector.verified()
        and detector.loaded()
        and _is_number(info.get("model_init_ms"))
        and _is_number(info.get("warmup_ms")),
        f"init={info.get('model_init_ms')}ms warmup={info.get('warmup_ms')}ms",
    )
    runner.check(
        "provenance metadata matches the approved YOLOX-Nano artifact",
        info.get("artifact") == str(path)
        and CV_DETECTION_MODEL_ID == "yolox-nano-onnx-0.1.1rc0"
        and CV_DETECTION_MODEL_VERSION == "0.1.1rc0"
        and CV_DETECTION_LICENSE == "Apache-2.0"
        and CV_DETECTION_SOURCE.endswith("/0.1.1rc0/yolox_nano.onnx"),
    )
    cached = detector.readiness()
    runner.check("successful readiness is cached without re-running checks", cached is info or cached == info)
    if not ready:
        runner.skip("live detector inference checks", f"readiness status={info.get('status')} error={info.get('error_code')}")
    return info


def taxonomy_checks(runner: Runner) -> None:
    runner.check(
        "COCO-80 class space is complete and ordered",
        len(taxonomy.COCO80) == 80
        and len(set(taxonomy.COCO80)) == 80
        and all(taxonomy.class_name_for_id(i) == taxonomy.COCO80[i] for i in range(80)),
    )
    rejected = 0
    for bad in (-1, 80, 999):
        try:
            taxonomy.class_name_for_id(bad)
        except ValueError:
            rejected += 1
    runner.check("unknown class ids are rejected rather than remapped", rejected == 3)
    group_ok = (
        taxonomy.category_group("person") == "person"
        and all(
            taxonomy.category_group(name) == "animal"
            for name in ("bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe")
        )
        and all(
            taxonomy.category_group(name) == "vehicle"
            for name in ("bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat")
        )
        and all(
            taxonomy.category_group(name) == "furniture"
            for name in ("chair", "couch", "bed", "dining table", "toilet")
        )
        and all(taxonomy.category_group(name) == "other" for name in ("backpack", "vase", "tie"))
        and taxonomy.category_group("unknown_raw_class") == "other"
        and all(taxonomy.category_group(name) == "other" for name in taxonomy.UNSUPPORTED_CLASSES)
    )
    runner.check("class taxonomy groups match the M3.1 mapping", group_ok)
    coverage = taxonomy.class_coverage()
    runner.check(
        "class coverage marks door, window and building unsupported",
        len(coverage) == 83
        and all(coverage.get(name) == "unsupported" for name in ("door", "window", "building"))
        and all(coverage.get(name) == "supported" for name in taxonomy.COCO80),
    )


def live_checks(runner: Runner) -> None:
    fixtures = sorted(FIXTURE_DIR.glob("*.jpg"))
    runner.check("eight detection fixtures exist", len(fixtures) == 8, ", ".join(path.name for path in fixtures))
    if not fixtures:
        return

    fixture_results: dict[str, dict] = {}
    for path in fixtures:
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        prepared = preprocess.prepare(data)
        evidence = cv_engine.analyze_image(
            data,
            context={"source": "query", "category": "generated", "mime_type": "image/jpeg"},
        )
        fixture_results[path.name] = {
            "data": data,
            "digest": digest,
            "prepared": prepared,
            "evidence": evidence,
        }
        missing_sections = [key for key in M2_SECTIONS if key not in evidence]
        runner.check(
            f"{path.name}: engine analysis preserves all evidence sections",
            evidence.get("status") == "ok" and not missing_sections,
            ", ".join(missing_sections),
        )
        runner.check(
            f"{path.name}: pipeline version and M4+ scope boundary",
            (evidence.get("engine") or {}).get("pipeline_version") == CV_PIPELINE_VERSION == "1.1"
            and evidence.get("segmentation") == ({"status": "disabled"} if not SEGMENTATION_ENABLED else evidence.get("segmentation"))
            and evidence.get("depth") == ({"status": "disabled"} if not DEPTH_ESTIMATION_ENABLED else evidence.get("depth"))
            and not any(key in evidence for key in ("masks", "tracking", "embeddings", "detection_tracking")),
        )
        detections = evidence.get("detections") or {}
        validate_payload(
            runner,
            path.name,
            detections,
            original_dims=(prepared.original_width, prepared.original_height),
            analysis_dims=(prepared.analysis_width, prepared.analysis_height),
        )
        runner.check(
            f"{path.name}: source bytes unchanged",
            hashlib.sha256(path.read_bytes()).hexdigest() == digest,
        )

        spatial = evidence.get("spatial") or {}
        accepted = detections.get("detections") or []
        regions = spatial.get("regions") or []
        region_ok = (
            len(regions) == len(accepted)
            and [region.get("detection_id") for region in regions]
            == [item.get("detection_id") for item in accepted]
            and all(
                {"detection_index", "class", "confidence", "bbox", "center", "position", "area_ratio", "scale_hint"}
                <= set(region)
                and not any(token in str(key).lower() for key in region for token in FORBIDDEN_TOKENS)
                for region in regions
            )
            and spatial.get("coordinate_space") == "normalized_2d"
            and (spatial.get("image") or {}).get("width") == prepared.original_width
            and (spatial.get("image") or {}).get("height") == prepared.original_height
            and (spatial.get("depth") or {}).get("status") == "disabled"
        )
        runner.check(f"{path.name}: spatial regions additive detection_id and legacy keys preserved", region_ok)

        classification = evidence.get("classification") or {}
        person = classification.get("person") or {}
        counts = detections.get("counts") or {}
        runner.check(
            f"{path.name}: classification.person uses accepted detection counts",
            classification.get("status") in {"ok", "partial"}
            and person.get("count") == counts.get("person")
            and person.get("count_source") == "yolo"
            and person.get("count_status") == "ok"
            and isinstance(classification.get("labels"), list)
            and isinstance(classification.get("confident_labels"), list)
            and isinstance(classification.get("uncertain_labels"), list),
            f"person={person.get('count')} source={person.get('presence_source')}",
        )
        role = evidence.get("asset_role") or {}
        runner.check(
            f"{path.name}: asset_role remains metadata-only",
            role.get("role") == "production_shot"
            and role.get("status") == "ok"
            and role.get("visual_inference") is False
            and (role.get("provenance") or {}).get("uses_image_pixels") is False,
            str(role.get("role")),
        )

    multi = fixture_results["prod_multi_person_group.jpg"]
    multi_det = multi["evidence"]["detections"]
    multi_accepted = multi_det["detections"]
    multi_filtered = multi_det["filtered_detections"]
    runner.check(
        "multiple objects return distinct IDs and matching person count",
        len(multi_accepted) >= 2
        and len({item["detection_id"] for item in multi_accepted}) == len(multi_accepted)
        and multi_det["counts"]["person"] == sum(1 for item in multi_accepted if item["class"] == "person")
        and multi_det["counts"]["person"] >= 2,
        f"total={multi_det['counts']['total']} person={multi_det['counts']['person']}",
    )
    runner.check(
        "filtered boxes are preserved with reasons and not counted",
        len(multi_filtered) >= 1
        and all(item["decision"] == "filtered" and item["filter_reasons"] for item in multi_filtered)
        and any("below_threshold" in item["filter_reasons"] for item in multi_filtered)
        and multi_det["counts"]["total"] == len(multi_accepted),
    )

    outdoor = fixture_results["prod_outdoor_environment.jpg"]["evidence"]["detections"]
    runner.check(
        "multi-class fixture exercises animal and vehicle taxonomy groups",
        set(item["class"] for item in outdoor["detections"]) >= {"dog", "car", "bicycle"}
        and outdoor["counts"]["by_group"].get("animal", 0) >= 1
        and outdoor["counts"]["by_group"].get("vehicle", 0) >= 2
        and outdoor["counts"]["person"] == 0,
        str(outdoor["counts"]["by_group"]),
    )
    indoor = fixture_results["prod_indoor_environment.jpg"]["evidence"]["detections"]
    runner.check(
        "indoor fixture exercises furniture and other groups",
        indoor["counts"]["by_group"].get("furniture", 0) >= 1
        and indoor["counts"]["by_group"].get("other", 0) >= 1
        and all(item["class"] not in taxonomy.UNSUPPORTED_CLASSES for item in indoor["detections"]),
        str(indoor["counts"]["by_group"]),
    )
    wide = fixture_results["prod_wide_shot_distant_people.jpg"]["evidence"]["detections"]
    runner.check(
        "distant small people stay unconfirmed and missing is not proof of absence",
        wide["status"] == "ok"
        and wide["counts"]["total"] == 0
        and any(
            item["class"] == "person" and "below_threshold" in item["filter_reasons"]
            for item in wide["filtered_detections"]
        )
        and "not proof of absence" in wide["limitations"],
        f"filtered={len(wide['filtered_detections'])}",
    )

    base_prepared = multi["prepared"]
    geometry = base_prepared.geometry()
    first = detector.detect(base_prepared.image, geometry=geometry)
    second = detector.detect(base_prepared.image, geometry=geometry)
    stable_keys = ("detections", "filtered_detections", "counts", "accounting", "thresholds", "image", "analysis_size", "scale")
    runner.check(
        "repeated inference yields identical IDs and ordering",
        all(first.get(key) == second.get(key) for key in stable_keys)
        and all(first.get(key) == multi_det.get(key) for key in ("detections", "filtered_detections", "counts", "accounting")),
    )
    reset_detector_state()
    third = detector.detect(base_prepared.image, geometry=geometry)
    runner.check(
        "IDs and ordering stay stable after session reset and re-verification",
        all(third.get(key) == first.get(key) for key in stable_keys),
    )

    if cv2 is None:
        runner.skip("EXIF and downscale coordinate checks", "OpenCV unavailable")
        return

    base_image = cv2.imdecode(np.frombuffer(multi["data"], np.uint8), cv2.IMREAD_COLOR)
    rotated = cv2.rotate(base_image, cv2.ROTATE_90_COUNTERCLOCKWISE)
    exif_bytes = jpeg_with_exif_orientation(rotated, orientation=6)
    exif_prepared = preprocess.prepare(exif_bytes)
    exif_evidence = cv_engine.analyze_image(exif_bytes)
    exif_det = exif_evidence.get("detections") or {}
    runner.check(
        "EXIF orientation is applied at decode without altering source bytes",
        exif_prepared.status == "ok"
        and (exif_prepared.original_width, exif_prepared.original_height)
        == (base_prepared.original_width, base_prepared.original_height),
        f"{exif_prepared.original_width}x{exif_prepared.original_height}",
    )
    validate_payload(
        runner,
        "EXIF fixture",
        exif_det,
        original_dims=(exif_prepared.original_width, exif_prepared.original_height),
        analysis_dims=(exif_prepared.analysis_width, exif_prepared.analysis_height),
    )
    base_people = [item for item in multi_det["detections"] if item["class"] == "person"]
    exif_people = [item for item in exif_det.get("detections", []) if item["class"] == "person"]
    exif_pair_ok = len(base_people) == len(exif_people) and len(base_people) > 0
    for person in base_people:
        target = person["bbox_source_pixels"]
        nearest = min(
            (
                other["bbox_source_pixels"]
                for other in exif_people
            ),
            key=lambda box: sum(abs(box[i] - target[i]) for i in range(4)),
            default=None,
        )
        if nearest is None or max(abs(nearest[i] - target[i]) for i in range(4)) > 15.0:
            exif_pair_ok = False
    runner.check(
        "EXIF-decoded detections map to the same original-image pixel locations",
        exif_pair_ok and exif_det.get("image") == multi_det.get("image"),
        f"base_people={len(base_people)} exif_people={len(exif_people)}",
    )

    upscaled = cv2.resize(base_image, (3000, 2000), interpolation=cv2.INTER_CUBIC)
    ok, buffer = cv2.imencode(".jpg", upscaled, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    if not ok:
        runner.check("downscaled coordinate fixture encodes", False)
        return
    up_bytes = buffer.tobytes()
    up_prepared = preprocess.prepare(up_bytes)
    up_evidence = cv_engine.analyze_image(up_bytes)
    up_det = up_evidence.get("detections") or {}
    runner.check(
        "large image is downscaled to the configured analysis limit",
        up_prepared.status == "ok"
        and (up_prepared.original_width, up_prepared.original_height) == (3000, 2000)
        and max(up_prepared.analysis_width, up_prepared.analysis_height) == CV_IMAGE_MAX_DIMENSION
        and up_det.get("image") == {"width": 3000, "height": 2000}
        and up_det.get("analysis_size")
        == {"width": up_prepared.analysis_width, "height": up_prepared.analysis_height}
        and abs(float(up_det.get("scale") or 0.0) - round(up_prepared.scale, 6)) < 1e-9,
        f"scale={up_det.get('scale')} analysis={up_det.get('analysis_size')}",
    )
    validate_payload(
        runner,
        "downscaled fixture",
        up_det,
        original_dims=(up_prepared.original_width, up_prepared.original_height),
        analysis_dims=(up_prepared.analysis_width, up_prepared.analysis_height),
    )
    up_people = [item for item in up_det.get("detections", []) if item["class"] == "person"]
    norm_pair_ok = len(up_people) == len(base_people) and len(base_people) > 0
    for person in base_people:
        target = person["bbox_normalized"]
        nearest = min(
            (other["bbox_normalized"] for other in up_people),
            key=lambda box: sum(abs(box[key] - target[key]) for key in ("x_min", "y_min", "x_max", "y_max")),
            default=None,
        )
        if nearest is None or any(
            abs(nearest[key] - target[key]) > 0.02 for key in ("x_min", "y_min", "x_max", "y_max")
        ):
            norm_pair_ok = False
    runner.check(
        "downscaled detections map back to original-image pixels and normalized space",
        norm_pair_ok
        and up_det["detections"][0]["bbox_source_pixels"][2] > up_det["detections"][0]["bbox_pixels"]["x2"],
        f"base_person={len(base_people)} up_person={len(up_people)}",
    )

    confidence_filtered = detector.detect(base_prepared.image, geometry=geometry, confidence=0.99)
    validate_payload(runner, "confidence filter", confidence_filtered)
    runner.check(
        "confidence filtering moves rejected boxes to filtered_detections",
        confidence_filtered.get("status") == "ok"
        and confidence_filtered["counts"]["total"] == 0
        and confidence_filtered["counts"]["person"] == 0
        and len(confidence_filtered["filtered_detections"]) == confidence_filtered["counts"]["candidates"] > 0
        and all(
            "below_threshold" in item["filter_reasons"]
            for item in confidence_filtered["filtered_detections"]
        ),
    )
    cls_zero = classifier.classify(base_prepared.image, detection=confidence_filtered)
    runner.check(
        "classification.person ignores filtered persons and reports zero accepted",
        (cls_zero.get("person") or {}).get("count") == 0
        and (cls_zero.get("person") or {}).get("count_source") == "yolo"
        and (cls_zero.get("person") or {}).get("count_status") == "ok",
    )

    with patched(detector, CV_DETECTION_MIN_SIZE_PX=10000):
        min_filtered = detector.detect(base_prepared.image, geometry=geometry)
    validate_payload(runner, "min-size filter", min_filtered)
    runner.check(
        "minimum-size filtering uses original-pixel side lengths",
        min_filtered.get("status") == "ok"
        and min_filtered["counts"]["total"] == 0
        and len(min_filtered["filtered_detections"]) == min_filtered["counts"]["candidates"] > 0
        and all("below_min_size" in item["filter_reasons"] for item in min_filtered["filtered_detections"]),
    )

    with patched(detector, CV_DETECTION_MIN_SIZE_PX=10000):
        multi_reason = detector.detect(base_prepared.image, geometry=geometry, confidence=0.99)
    validate_payload(runner, "multiple filter reasons", multi_reason)
    multi_reasons = [
        item["filter_reasons"] for item in multi_reason.get("filtered_detections", [])
    ]
    runner.check(
        "multiple failing rules preserve every filter reason",
        multi_reasons
        and all("below_threshold" in reasons and "below_min_size" in reasons for reasons in multi_reasons)
        and (multi_reason.get("accounting") or {}).get("filtered_by_reason")
        == {"below_min_size": len(multi_reasons), "below_threshold": len(multi_reasons)},
    )

    with patched(detector, CV_DETECTION_CLASSES=["person"], CV_DETECTION_CLASS_DENYLIST=[]):
        allow_result = detector.detect(base_prepared.image, geometry=geometry)
    validate_payload(runner, "class allowlist", allow_result)
    runner.check(
        "class allowlist accepts only listed classes and preserves rejected boxes",
        allow_result.get("status") == "ok"
        and allow_result["counts"]["total"] == 3
        and all(item["class"] == "person" for item in allow_result["detections"])
        and any(
            item["class"] == "tie" and "class_filtered" in item["filter_reasons"]
            for item in allow_result["filtered_detections"]
        )
        and allow_result["thresholds"]["classes"] == ["person"],
    )

    with patched(detector, CV_DETECTION_CLASSES=[], CV_DETECTION_CLASS_DENYLIST=["person"]):
        deny_result = detector.detect(base_prepared.image, geometry=geometry)
    validate_payload(runner, "class denylist", deny_result)
    cls_denied = classifier.classify(base_prepared.image, detection=deny_result)
    runner.check(
        "class denylist filters persons and classification person count stays zero",
        deny_result.get("status") == "ok"
        and deny_result["counts"]["person"] == 0
        and deny_result["counts"]["total"] == 1
        and any(
            item["class"] == "person" and "class_filtered" in item["filter_reasons"]
            for item in deny_result["filtered_detections"]
        )
        and (cls_denied.get("person") or {}).get("count") == 0
        and (cls_denied.get("person") or {}).get("count_source") == "yolo",
    )

    with patched(detector, CV_DETECTION_MAX_DETECTIONS=2):
        truncated = detector.detect(base_prepared.image, geometry=geometry)
    validate_payload(runner, "max-detection cap", truncated)
    runner.check(
        "max-detection cap moves overflow to filtered with explicit reason",
        truncated.get("status") == "ok"
        and len(truncated["detections"]) == 2
        and truncated["counts"]["truncated"] == 2
        and sum(
            1
            for item in truncated["filtered_detections"]
            if "truncated_by_max_detections" in item["filter_reasons"]
        )
        == 2
        and truncated["thresholds"]["max_detections"] == 2
        and truncated["counts"]["candidates"]
        == truncated["counts"]["total"] + truncated["counts"]["filtered"],
    )

    with patched(detector, CV_DETECTION_CANDIDATE_FLOOR=0.2):
        floor_result = detector.detect(base_prepared.image, geometry=geometry)
    validate_payload(runner, "candidate floor", floor_result)
    floor_acct = floor_result.get("accounting") or {}
    base_acct = multi_det.get("accounting") or {}
    runner.check(
        "candidate floor accounting separates raw slots from model candidates",
        floor_result.get("status") == "ok"
        and floor_result["thresholds"]["candidate_floor"] == 0.2
        and floor_acct.get("below_candidate_floor", 0) + floor_acct.get("model_candidates", 0) == 3549
        and floor_acct.get("model_candidates", 9999) < base_acct.get("model_candidates", 0)
        and all(item["confidence"] >= 0.2 for item in floor_result["detections"])
        and all(item["confidence"] >= 0.2 for item in floor_result["filtered_detections"]),
        f"candidates={floor_acct.get('model_candidates')} base={base_acct.get('model_candidates')}",
    )
    runner.check(
        "real run records NMS suppression outside the ONNX graph",
        base_acct.get("nms_input", 0) > base_acct.get("nms_output", 0)
        and base_acct.get("nms_suppressed") == base_acct.get("nms_input", 0) - base_acct.get("nms_output", 0)
        and multi_det["model_provenance"].get("nms_required_by_architecture") is True,
    )

    boxes = np.array(
        [[10, 10, 50, 50], [12, 12, 48, 48], [10, 10, 50, 50], [200, 200, 260, 260]],
        dtype=np.float32,
    )
    scores = np.array([0.9, 0.8, 0.7, 0.6], dtype=np.float32)
    class_ids = np.array([0, 0, 1, 0], dtype=np.int64)
    keep = detector._class_aware_nms(boxes, scores, class_ids, 0.45)
    runner.check(
        "class-aware NMS suppresses same-class overlap and keeps other classes",
        keep == [0, 2, 3],
        str(keep),
    )

    other_context = cv_engine.analyze_image(
        multi["data"],
        context={"source": "query", "category": "character", "mime_type": "image/jpeg"},
    )
    changed_context = cv_engine.analyze_image(
        multi["data"],
        context={"source": "query", "category": "generated", "mime_type": "image/jpeg"},
    )
    runner.check(
        "asset_role follows metadata only while visual evidence is unchanged",
        (other_context.get("asset_role") or {}).get("role") == "character_reference"
        and (changed_context.get("asset_role") or {}).get("role") == "production_shot"
        and all(
            (other_context.get("classification") or {}).get(key)
            == (changed_context.get("classification") or {}).get(key)
            for key in ("status", "labels", "confident_labels", "uncertain_labels", "person", "groups", "method")
        )
        and all(
            (other_context.get("detections") or {}).get(key)
            == (changed_context.get("detections") or {}).get(key)
            for key in ("status", "detections", "filtered_detections", "counts", "accounting")
        )
        and other_context.get("quality") == changed_context.get("quality"),
    )


def failure_checks(runner: Runner, data: bytes) -> None:
    original_dir = detector.CV_DETECTION_MODEL_DIR
    original_artifact = detector.CV_DETECTION_ARTIFACT
    original_import = detector._import_onnxruntime
    original_detect = detector.detect
    original_postprocess = detector._postprocess
    pinned_path = detector.artifact_path()

    def analyze_and_check(label: str, expected_status: str, expected_code: str, expected_method: str) -> None:
        evidence = cv_engine.analyze_image(data)
        detections = evidence.get("detections") or {}
        validate_payload(runner, label, detections)
        runner.check(
            f"{label}: isolation returns {expected_status}/{expected_code}",
            evidence.get("status") == "ok"
            and detections.get("status") == expected_status
            and detections.get("error_code") == expected_code,
            f"{detections.get('status')}/{detections.get('error_code')}",
        )
        classification = evidence.get("classification") or {}
        person = classification.get("person") or {}
        spatial = evidence.get("spatial") or {}
        runner.check(
            f"{label}: other sections and classification degrade cleanly",
            bool(evidence.get("quality"))
            and bool((evidence.get("colors") or {}).get("dominant"))
            and bool(evidence.get("preprocessing"))
            and bool(evidence.get("asset_role"))
            and classification.get("status") in {"ok", "partial"}
            and person.get("count") is None
            and person.get("count_status") == expected_status
            and person.get("count_source") is None
            and spatial.get("regions") == []
            and (evidence.get("engine") or {}).get("modules", {}).get("yolo") == expected_method,
        )

    try:
        with tempfile.TemporaryDirectory() as tmp:
            with patched(detector, CV_DETECTION_MODEL_DIR=Path(tmp), CV_DETECTION_ARTIFACT="yolox_nano.onnx"):
                reset_detector_state()
                info = detector.readiness(refresh=True)
                runner.check(
                    "missing artifact reports unavailable without downloads",
                    info.get("ready") is False
                    and info.get("status") == "unavailable"
                    and info.get("error_code") == "detector_artifact_missing"
                    and info.get("availability") is False
                    and (info.get("checks") or {}).get("artifact_exists", {}).get("ok") is False
                    and "never downloads" in str(info.get("error", "")).lower(),
                    str(info.get("error_code")),
                )
                analyze_and_check("missing artifact", "unavailable", "detector_artifact_missing", "unavailable")
                reg = registry.snapshot(refresh=True)
                runner.check(
                    "missing artifact registry status and legacy map stay compatible",
                    reg["yolo"]["status"] == "unavailable"
                    and reg["yolo"]["legacy"] == "unavailable"
                    and bool(reg["yolo"].get("error"))
                    and reg["opencv"]["status"] == "ready",
                )
        reset_detector_state()
        runner.check("detector recovers after missing artifact removed", detector.readiness(refresh=True).get("ready") is True)

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "yolox_nano.onnx"
            target.write_bytes(b"corrupted-artifact")
            with patched(detector, CV_DETECTION_MODEL_DIR=Path(tmp), CV_DETECTION_ARTIFACT="yolox_nano.onnx"):
                reset_detector_state()
                info = detector.readiness(refresh=True)
                runner.check(
                    "size-mismatched artifact fails without loading",
                    info.get("status") == "failed"
                    and info.get("error_code") == "detector_artifact_size_mismatch"
                    and info.get("availability") is True
                    and (info.get("checks") or {}).get("artifact_size", {}).get("ok") is False
                    and "model_initialized" not in (info.get("checks") or {}),
                )
                analyze_and_check("size mismatch", "failed", "detector_artifact_size_mismatch", "failed")
                reg = registry.snapshot(refresh=True)
                runner.check(
                    "size-mismatched artifact isolates yolo registry entry",
                    reg["yolo"]["status"] == "failed" and reg["yolo"]["legacy"] == "failed",
                )

        with tempfile.TemporaryDirectory() as tmp:
            corrupt = bytearray(pinned_path.read_bytes())
            corrupt[-1] ^= 0xFF
            target = Path(tmp) / "yolox_nano.onnx"
            target.write_bytes(bytes(corrupt))
            with patched(detector, CV_DETECTION_MODEL_DIR=Path(tmp), CV_DETECTION_ARTIFACT="yolox_nano.onnx"):
                reset_detector_state()
                info = detector.readiness(refresh=True)
                runner.check(
                    "checksum-mismatched artifact fails verification",
                    info.get("status") == "failed"
                    and info.get("error_code") == "detector_artifact_checksum_mismatch"
                    and (info.get("checks") or {}).get("artifact_size", {}).get("ok") is True
                    and (info.get("checks") or {}).get("artifact_checksum", {}).get("ok") is False,
                )
                analyze_and_check("checksum mismatch", "failed", "detector_artifact_checksum_mismatch", "failed")
        reset_detector_state()
        runner.check("detector recovers after corrupt artifact removed", detector.readiness(refresh=True).get("ready") is True)

        def broken_import():
            raise ImportError("onnxruntime blocked for isolation test")

        with patched(detector, _import_onnxruntime=broken_import):
            reset_detector_state()
            info = detector.readiness(refresh=True)
            runner.check(
                "missing runtime reports unavailable after artifact verification",
                info.get("status") == "unavailable"
                and info.get("error_code") == "detector_runtime_unavailable"
                and info.get("availability") is False
                and (info.get("checks") or {}).get("artifact_checksum", {}).get("ok") is True
                and (info.get("checks") or {}).get("runtime_import", {}).get("ok") is False,
            )
            analyze_and_check("runtime missing", "unavailable", "detector_runtime_unavailable", "unavailable")
            reg = registry.snapshot(refresh=True)
            runner.check(
                "missing runtime isolates yolo registry entry",
                reg["yolo"]["status"] == "unavailable"
                and reg["yolo"]["legacy"] == "unavailable"
                and reg["opencv"]["status"] == "ready",
            )

        def fake_ort(*, init_error=None, run_error=None, warmup_output=None):
            output = warmup_output
            if output is None:
                output = np.zeros((1, detector._RAW_SLOTS, 85), dtype=np.float32)

            class FakeSession:
                def get_inputs(self):
                    return [SimpleNamespace(name="images", shape=[1, 3, 416, 416])]

                def get_outputs(self):
                    return [SimpleNamespace(name="output", shape=[1, detector._RAW_SLOTS, 85])]

                def run(self, output_names, feed):
                    if run_error:
                        raise RuntimeError(run_error)
                    return [output]

            class FakeOrt:
                __version__ = "0.0-fake"

                class SessionOptions:
                    intra_op_num_threads = 0
                    inter_op_num_threads = 0
                    graph_optimization_level = 0

                class GraphOptimizationLevel:
                    ORT_ENABLE_ALL = 0

                @staticmethod
                def get_available_providers():
                    return ["CPUExecutionProvider"]

                @staticmethod
                def InferenceSession(*args, **kwargs):
                    if init_error:
                        raise RuntimeError(init_error)
                    return FakeSession()

            return FakeOrt

        with patched(detector, _import_onnxruntime=lambda: fake_ort(init_error="init failed")):
            reset_detector_state()
            info = detector.readiness(refresh=True)
            runner.check(
                "initialization failure prevents ready status",
                info.get("status") == "failed"
                and info.get("error_code") == "detector_init_failed"
                and (info.get("checks") or {}).get("model_initialized", {}).get("ok") is False
                and "inference_success" not in (info.get("checks") or {}),
            )
            analyze_and_check("init failure", "failed", "detector_init_failed", "failed")

        with patched(detector, _import_onnxruntime=lambda: fake_ort(run_error="warmup failed")):
            reset_detector_state()
            info = detector.readiness(refresh=True)
            runner.check(
                "warmup inference failure prevents ready status",
                info.get("status") == "failed"
                and info.get("error_code") == "detector_warmup_failed"
                and (info.get("checks") or {}).get("model_initialized", {}).get("ok") is True
                and (info.get("checks") or {}).get("inference_success", {}).get("ok") is False,
            )
            analyze_and_check("warmup failure", "failed", "detector_warmup_failed", "failed")

        bad_output = np.zeros((1, 10, 85), dtype=np.float32)
        with patched(detector, _import_onnxruntime=lambda: fake_ort(warmup_output=bad_output)):
            reset_detector_state()
            info = detector.readiness(refresh=True)
            runner.check(
                "unsupported model output shape fails warmup validation",
                info.get("status") == "failed"
                and info.get("error_code") == "detector_warmup_failed"
                and "ValueError" in str(
                    (info.get("checks") or {}).get("inference_success", {}).get("error", "")
                ),
            )
        reset_detector_state()
        runner.check("detector recovers after restoring runtime", detector.readiness(refresh=True).get("ready") is True)

        def failing_postprocess(*args, **kwargs):
            raise RuntimeError("postprocess test failure")

        with patched(detector, _postprocess=failing_postprocess):
            analyze_and_check("inference failure", "failed", "detector_inference_failed", "failed")

        def unexpected_exception(*args, **kwargs):
            raise RuntimeError("unexpected detector crash")

        with patched(detector, detect=unexpected_exception):
            analyze_and_check("exception isolation", "failed", "detector_exception", "failed")

        with patched(cv_engine, CV_DETECTION_ENABLED=False), patched(registry, CV_DETECTION_ENABLED=False):
            reset_detector_state()
            evidence = cv_engine.analyze_image(data)
            detections = evidence.get("detections") or {}
            validate_payload(runner, "disabled detector", detections)
            reg = registry.snapshot(refresh=True)
            runner.check(
                "disabled detector stays explicit and isolated",
                detections.get("status") == "disabled"
                and detections.get("counts") == {
                    "total": 0,
                    "person": 0,
                    "candidates": 0,
                    "filtered": 0,
                    "truncated": 0,
                    "by_group": {},
                }
                and evidence.get("status") == "ok"
                and (evidence.get("engine") or {}).get("modules", {}).get("yolo") == "disabled"
                and (evidence.get("classification") or {}).get("person", {}).get("count") is None
                and reg["yolo"]["status"] == "disabled"
                and reg["yolo"]["legacy"] == "disabled"
                and reg["opencv"]["status"] == "ready",
            )
        reset_detector_state()

        invalid_image = detector.detect(None)
        invalid_geometry = detector.detect(
            np.zeros((32, 32, 3), dtype=np.uint8),
            geometry={"width": 0, "height": 0, "scale": 0.0},
        )
        invalid_channels = detector.detect(np.zeros((32, 32, 4), dtype=np.uint8))
        runner.check(
            "invalid image and geometry inputs fail closed without exceptions",
            invalid_image.get("status") == "failed"
            and invalid_image.get("error_code") == "detector_invalid_image"
            and invalid_geometry.get("status") == "failed"
            and invalid_geometry.get("error_code") == "detector_invalid_geometry"
            and invalid_channels.get("status") == "failed"
            and invalid_channels.get("error_code") == "detector_invalid_image"
            and invalid_image.get("counts", {}).get("total") == 0,
        )
    finally:
        detector.CV_DETECTION_MODEL_DIR = original_dir
        detector.CV_DETECTION_ARTIFACT = original_artifact
        detector._import_onnxruntime = original_import
        detector.detect = original_detect
        detector._postprocess = original_postprocess
        reset_detector_state()
    runner.check("detector is ready after failure-isolation checks", detector.readiness(refresh=True).get("ready") is True)
    runner.check(
        "real pinned artifact unchanged by failure-isolation tests",
        pinned_path.is_file()
        and pinned_path.stat().st_size == CV_DETECTION_ARTIFACT_SIZE_BYTES
        and detector.sha256_of(pinned_path) == CV_DETECTION_SHA256,
    )


def registry_checks(runner: Runner) -> None:
    reset_detector_state()
    status = cv_engine.engine_status()
    legacy = status.get("modules") or {}
    details = status.get("module_details") or {}
    runner.check("health compatibility keeps every legacy module key", set(legacy) == LEGACY_MODULES, str(sorted(legacy)))
    runner.check(
        "legacy module values stay in the documented vocabulary",
        all(value in LEGACY_MODULE_VALUES for value in legacy.values()),
        str(legacy),
    )
    runner.check("module_details cover every legacy module", set(details) == LEGACY_MODULES)
    runner.check(
        "health reports pipeline version 1.1 and processing config",
        status.get("pipeline_version") == CV_PIPELINE_VERSION == "1.1"
        and (status.get("device_detail") or {}).get("selected")
        and (status.get("preprocessing") or {}).get("confidence", {}).get("detection") == CV_DETECTION_CONFIDENCE,
    )
    yolo = details.get("yolo") or {}
    checks = yolo.get("checks") or {}
    runner.check(
        "registry yolo entry exposes verified detector readiness and provenance",
        legacy.get("yolo") == "ready"
        and yolo.get("status") == "ready"
        and yolo.get("verified") is True
        and yolo.get("framework") == "onnxruntime"
        and yolo.get("model") == CV_DETECTION_MODEL_ID
        and yolo.get("model_version") == CV_DETECTION_MODEL_VERSION
        and bool(yolo.get("version"))
        and yolo.get("license") == CV_DETECTION_LICENSE
        and yolo.get("source") == CV_DETECTION_SOURCE
        and yolo.get("sha256") == CV_DETECTION_SHA256
        and all((checks.get(key) or {}).get("ok") is True for key in CHECK_KEYS)
        and yolo.get("failure_reasons") == [],
        f"{yolo.get('model')} · {yolo.get('version')}",
    )
    coverage = yolo.get("class_coverage") or {}
    runner.check(
        "registry exposes class coverage and identity boundary",
        all(coverage.get(name) == "unsupported" for name in ("door", "window", "building"))
        and "no character identity" in str(yolo.get("identity_scope", "")).lower()
        and yolo.get("coordinate_space") == "source_image_pixels",
    )
    caps = (status.get("capabilities") or {}).get("object_detection") or {}
    runner.check(
        "object detection capability model metadata is exposed",
        caps.get("implemented") is True
        and caps.get("available") is True
        and (caps.get("model") or {}).get("id") == CV_DETECTION_MODEL_ID
        and (caps.get("model") or {}).get("version") == CV_DETECTION_MODEL_VERSION
        and (caps.get("model") or {}).get("framework") == "onnxruntime"
        and (caps.get("model") or {}).get("license") == CV_DETECTION_LICENSE
        and (caps.get("model") or {}).get("source") == CV_DETECTION_SOURCE
        and (caps.get("model") or {}).get("sha256") == CV_DETECTION_SHA256
        and caps.get("coordinate_space") == "source_image_pixels"
        and caps.get("bbox_format") == ["x_min", "y_min", "x_max", "y_max"]
        and (caps.get("class_coverage") or {}).get("door") == "unsupported",
    )
    runner.check(
        "only verified registry modules report ready",
        all(
            entry.get("status") != "ready" or entry.get("verified") is True
            for entry in details.values()
        ),
    )
    runner.check(
        "M4/M6/M7 capabilities remain out of scope",
        (status.get("capabilities") or {}).get("depth", {}).get("implemented") is False
        and (status.get("capabilities") or {}).get("tracking", {}).get("implemented") is False
        and (status.get("capabilities") or {}).get("embeddings", {}).get("implemented") is False
        and (SEGMENTATION_ENABLED or details.get("segmentation", {}).get("status") == "disabled")
        and (DEPTH_ESTIMATION_ENABLED or details.get("depth", {}).get("status") == "disabled"),
    )


async def wait_for_analysis(client, session_id: str, timeout: float = 45.0) -> dict:
    deadline = time.monotonic() + timeout
    latest: dict = {}
    while time.monotonic() < deadline:
        response = await client.get(f"/api/sessions/{session_id}/analyses")
        if response.status_code == 200:
            items = response.json().get("items", [])
            latest = items[0] if items else {}
            if latest.get("status") in {"ready", "failed"}:
                return latest
        await asyncio.sleep(0.5)
    return latest


async def http_checks(runner: Runner, base_url: str) -> None:
    import httpx

    base_url = base_url.rstrip("/")
    async with httpx.AsyncClient(base_url=base_url, timeout=120.0, trust_env=False) as client:
        try:
            health = await client.get("/api/health")
        except Exception as exc:
            runner.check("health endpoint reachable", False, exc.__class__.__name__)
            return
        body = health.json() if health.status_code == 200 else {}
        cv = body.get("computer_vision") or {}
        legacy = cv.get("modules") or {}
        details = cv.get("module_details") or {}
        runner.check("health endpoint reachable", health.status_code == 200, str(health.status_code))
        runner.check(
            "health keeps legacy seven-module contract and allowed values",
            set(legacy) == LEGACY_MODULES
            and all(value in LEGACY_MODULE_VALUES for value in legacy.values())
            and legacy.get("opencv") == "ready"
            and legacy.get("yolo") == "ready",
            str(legacy),
        )
        runner.check(
            "health module_details cover every legacy module",
            set(details) == LEGACY_MODULES,
        )
        runner.check(
            "health exposes pipeline version and device detail",
            cv.get("pipeline_version") == CV_PIPELINE_VERSION == "1.1"
            and bool((cv.get("device_detail") or {}).get("selected")),
            f"{cv.get('pipeline_version')} · {(cv.get('device_detail') or {}).get('selected')}",
        )
        yolo = details.get("yolo") or {}
        checks = yolo.get("checks") or {}
        runner.check(
            "health module_details.yolo exposes verified provenance",
            yolo.get("status") == "ready"
            and yolo.get("verified") is True
            and yolo.get("framework") == "onnxruntime"
            and yolo.get("model") == CV_DETECTION_MODEL_ID
            and yolo.get("model_version") == CV_DETECTION_MODEL_VERSION
            and bool(yolo.get("version"))
            and yolo.get("license") == CV_DETECTION_LICENSE
            and yolo.get("source") == CV_DETECTION_SOURCE
            and yolo.get("sha256") == CV_DETECTION_SHA256
            and bool(yolo.get("artifact"))
            and all((checks.get(key) or {}).get("ok") is True for key in CHECK_KEYS),
            f"{yolo.get('model')} · runtime {yolo.get('version')}",
        )
        coverage = yolo.get("class_coverage") or {}
        runner.check(
            "health marks door, window and building unsupported for detection",
            all(coverage.get(name) == "unsupported" for name in ("door", "window", "building"))
            and (coverage.get("person") == "supported"),
        )
        caps = (cv.get("capabilities") or {}).get("object_detection") or {}
        runner.check(
            "health object_detection capability matches detector contract",
            caps.get("implemented") is True
            and caps.get("available") is True
            and (caps.get("model") or {}).get("id") == CV_DETECTION_MODEL_ID
            and (caps.get("model") or {}).get("version") == CV_DETECTION_MODEL_VERSION
            and caps.get("coordinate_space") == "source_image_pixels"
            and caps.get("bbox_format") == ["x_min", "y_min", "x_max", "y_max"]
            and (caps.get("class_coverage") or {}).get("door") == "unsupported"
            and "no character identity" in str(caps.get("identity_scope", "")).lower(),
        )
        runner.check(
            "health does not expose API keys",
            "GEMINI_API_KEY" not in health.text and "api_key" not in health.text.lower(),
        )

        fixture = FIXTURE_DIR / "prod_multi_person_group.jpg"
        session_id = ""
        try:
            created = await client.post("/api/sessions")
            session_id = created.json().get("session_id", "") if created.status_code == 201 else ""
            runner.check("create query session", bool(session_id), created.text[:120] if not session_id else "")
            if not session_id:
                return
            uploaded = await client.post(
                f"/api/sessions/{session_id}/images",
                data={"role": "generated"},
                files={"file": (fixture.name, fixture.read_bytes(), "image/jpeg")},
            )
            asset_id = uploaded.json().get("id") if uploaded.status_code == 201 else None
            runner.check("upload fixture to query session", uploaded.status_code == 201, uploaded.text[:120])
            if not asset_id:
                return
            analysis = await wait_for_analysis(client, session_id)
            runner.check("query analysis reaches ready", analysis.get("status") == "ready", str(analysis.get("status")))
            evidence = analysis.get("evidence") or {}
            detections = evidence.get("detections") or {}
            validate_payload(
                runner,
                "HTTP query analysis",
                detections,
                original_dims=(1536, 1024),
                analysis_dims=(1536, 1024),
            )
            runner.check(
                "HTTP query analysis persists extended detection evidence",
                evidence.get("status") == "ok"
                and detections.get("status") == "ok"
                and detections.get("counts", {}).get("person", 0) >= 2
                and (evidence.get("classification") or {}).get("person", {}).get("count")
                == detections.get("counts", {}).get("person")
                and (evidence.get("asset_role") or {}).get("role") == "production_shot"
                and (evidence.get("segmentation") or {}).get("status") == "disabled",
            )
            single = await client.get(f"/api/sessions/{session_id}/images/{asset_id}/analysis")
            single_evidence = single.json().get("evidence") if single.status_code == 200 else {}
            single_det = (single_evidence or {}).get("detections") or {}
            runner.check(
                "single-asset analysis endpoint returns the extended detections contract",
                single.status_code == 200
                and single_det.get("status") == "ok"
                and single_det.get("counts") == detections.get("counts")
                and (single_det.get("model_provenance") or {}).get("sha256") == CV_DETECTION_SHA256,
            )
        finally:
            if session_id:
                deleted = await client.delete(f"/api/sessions/{session_id}")
                gone = await client.get(f"/api/sessions/{session_id}")
                runner.check(
                    "test query session cleanup",
                    deleted.status_code == 204 and gone.status_code == 404,
                    f"{deleted.status_code}/{gone.status_code}",
                )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="", help="also verify health and Query evidence over HTTP")
    args = parser.parse_args()

    if cv2 is None:
        raise SystemExit("OpenCV is required for these checks.")

    runner = Runner()
    info = readiness_checks(runner)
    model_ready = bool(info.get("ready"))
    taxonomy_checks(runner)
    fixture = FIXTURE_DIR / "prod_multi_person_group.jpg"
    if not fixture.is_file():
        runner.check("multi-person fixture is present", False, str(fixture))
    elif model_ready:
        live_checks(runner)
    else:
        runner.skip("live fixture, coordinate and filtering checks", "pinned detector artifact or runtime unavailable")
    data = fixture.read_bytes() if fixture.is_file() else b""
    if data:
        failure_checks(runner, data)
    if model_ready:
        registry_checks(runner)
    else:
        runner.skip("registry readiness checks", "pinned detector artifact or runtime unavailable")
    if args.base_url:
        asyncio.run(http_checks(runner, args.base_url))

    print()
    print(f"{runner.skips} skip(s), {runner.failures} failure(s).")
    if runner.failures:
        return 1
    print("All detection checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
