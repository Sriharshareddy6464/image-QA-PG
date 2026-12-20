from __future__ import annotations

import json
import math
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.config import CV_DETECTION_MODEL_ID, CV_DETECTION_MODEL_VERSION, CV_PIPELINE_VERSION
from app.services.cv import detector

DETECTION_EVIDENCE_SCHEMA_VERSION = "m3.3-detection-evidence.v1"
RUN_STATUSES = {"ok", "disabled", "skipped", "unavailable", "failed"}
DECISIONS = {"accepted", "filtered"}


@dataclass
class DetectionRunRecord:
    seq: int
    id: str
    schema_version: str
    scope: str
    session_id: str | None
    batch_id: str | None
    asset_id: str
    job_id: str | None
    job_attempt: int | None
    status: str
    pipeline_version: str
    model_id: str
    model_version: str
    model_name: str | None
    artifact_sha256: str | None
    device: str | None
    duration_ms: int | None
    counts: dict
    accounting: dict
    thresholds: dict
    preprocessing: dict
    model_provenance: dict
    readiness: dict
    class_coverage: dict
    coordinate_space: str | None
    canonical_coordinate_space: str | None
    bbox_format: list
    coordinate_note: str | None
    detection_id_scheme: str | None
    identity_scope: str | None
    limitations: list
    note: str | None
    error: str | None
    error_code: str | None
    created_at: datetime
    updated_at: datetime


@dataclass
class DetectionObjectRecord:
    seq: int
    id: str
    run_id: str
    detection_id: str
    asset_id: str
    session_id: str | None
    batch_id: str | None
    scope: str
    schema_version: str
    model_id: str
    model_version: str
    model_name: str | None
    pipeline_version: str
    status: str
    decision: str
    filter_reasons: list
    class_name: str
    class_id: int
    category_group: str
    confidence: float
    bbox: dict
    bbox_pixels: dict
    bbox_normalized: dict
    bbox_source_pixels: list
    centroid_source_pixels: list
    centroid_normalized: dict
    area_ratio: float | None
    image_width: int | None
    image_height: int | None
    preprocessing: dict
    model_provenance: dict
    readiness: dict
    error: str | None
    error_code: str | None
    created_at: datetime


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat()


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _json_dict(value: str | None) -> dict:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _json_list(value: str | None) -> list:
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return []
    return parsed if isinstance(parsed, list) else []


def _as_dict(value: Any) -> dict:
    return dict(value) if isinstance(value, dict) else {}


def _as_list(value: Any) -> list:
    return list(value) if isinstance(value, list) else []


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and math.isfinite(value) and value.is_integer():
        return int(value)
    return None


def _area_ratio(item: dict, image_width: int | None, image_height: int | None) -> float | None:
    normalized = item.get("bbox_normalized")
    if isinstance(normalized, dict):
        x_min = _as_float(normalized.get("x_min"))
        y_min = _as_float(normalized.get("y_min"))
        x_max = _as_float(normalized.get("x_max"))
        y_max = _as_float(normalized.get("y_max"))
        if None not in {x_min, y_min, x_max, y_max}:
            area = max(0.0, x_max - x_min) * max(0.0, y_max - y_min)
            return round(area, 4)
    source = item.get("bbox_source_pixels")
    if isinstance(source, (list, tuple)) and len(source) == 4 and image_width and image_height:
        x1, y1, x2, y2 = (_as_float(value) for value in source)
        if None not in {x1, y1, x2, y2}:
            area = max(0.0, x2 - x1) * max(0.0, y2 - y1)
            return round(area / float(image_width * image_height), 4)
    return None


def detection_payload_for_result(result: dict, *, cv_enabled: bool = True) -> dict:
    """Return the M3.2 detection payload, synthesizing an honest failure payload if absent."""
    raw = result.get("detections")
    if isinstance(raw, dict):
        return raw
    if not cv_enabled:
        status = "disabled"
        error = result.get("error") or "Local computer vision is disabled (CV_ENABLED=false)."
        error_code = result.get("error_code") or "cv_disabled"
    elif result.get("status") == "ok":
        status = "failed"
        error = "Detection evidence is missing from the pipeline result."
        error_code = "detection_evidence_missing"
    else:
        status = "failed"
        error = result.get("error") or "Visual analysis failed before detection ran."
        error_code = result.get("error_code") or "analysis_failed"
    return detector.empty_result(status=status, error=error, error_code=error_code)


def prepare_detection_run(
    result: dict | None,
    *,
    scope: str,
    asset_id: str,
    session_id: str | None = None,
    batch_id: str | None = None,
    job_id: str | None = None,
    job_attempt: int | None = None,
    cv_enabled: bool = True,
    created_at: datetime | None = None,
) -> dict:
    """Build a transaction-ready run row and detection object rows from M3.2 evidence."""
    result_data = result if isinstance(result, dict) else {}
    payload = detection_payload_for_result(result_data, cv_enabled=cv_enabled)
    moment = created_at or _now()
    stamp = _iso(moment)
    run_id = uuid.uuid4().hex[:12]

    provenance = _as_dict(payload.get("model_provenance"))
    status = str(payload.get("status") or "failed").strip().lower()
    error = payload.get("error") if isinstance(payload.get("error"), str) else None
    error_code = payload.get("error_code") if isinstance(payload.get("error_code"), str) else None
    if status not in RUN_STATUSES:
        error = error or f"Unsupported detection status '{status}' persisted as failed."
        error_code = error_code or "invalid_detector_status"
        status = "failed"
    if status != "ok" and not error:
        error = "Detection stage did not complete successfully."

    engine = _as_dict(result_data.get("engine"))
    pipeline_version = str(
        engine.get("pipeline_version")
        or provenance.get("stage_version")
        or CV_PIPELINE_VERSION
    )
    model_id = str(
        provenance.get("id") or payload.get("model") or CV_DETECTION_MODEL_ID
    )[:128]
    model_version = str(
        provenance.get("version") or CV_DETECTION_MODEL_VERSION
    )[:64]
    model_name = provenance.get("name") if isinstance(provenance.get("name"), str) else None
    artifact_sha256 = (
        str(provenance.get("sha256"))[:64]
        if provenance.get("sha256") not in (None, "")
        else None
    )
    device = (
        str(payload.get("device") or provenance.get("device"))[:32]
        if (payload.get("device") or provenance.get("device"))
        else None
    )
    timing = _as_dict(payload.get("timing_ms"))
    duration_ms = _as_int(timing.get("total"))
    if duration_ms is None:
        duration_ms = _as_int(result_data.get("duration_ms")) if status != "ok" else None

    preprocessing = _as_dict(result_data.get("preprocessing"))
    readiness = {
        "status": provenance.get("readiness") or status,
        "checks": _as_dict(provenance.get("checks")),
    }
    counts = _as_dict(payload.get("counts"))
    accounting = _as_dict(payload.get("accounting"))

    image_info = _as_dict(payload.get("image"))
    fallback_width = _as_int(image_info.get("width"))
    fallback_height = _as_int(image_info.get("height"))

    objects: list[dict] = []
    for list_name, decision in (("detections", "accepted"), ("filtered_detections", "filtered")):
        items = payload.get(list_name)
        if not isinstance(items, list):
            continue
        for index, raw_item in enumerate(items, start=1):
            if not isinstance(raw_item, dict):
                continue
            detection_id = str(raw_item.get("detection_id") or f"det_{index:04d}")
            item_decision = decision
            raw_width = _as_int(raw_item.get("image_width"))
            raw_height = _as_int(raw_item.get("image_height"))
            image_width = raw_width if raw_width is not None else fallback_width
            image_height = raw_height if raw_height is not None else fallback_height
            raw_class_id = _as_int(raw_item.get("class_id"))
            confidence = _as_float(raw_item.get("confidence"))
            objects.append(
                {
                    "id": uuid.uuid4().hex[:12],
                    "detection_run_id": run_id,
                    "asset_id": asset_id,
                    "detection_id": detection_id[:32],
                    "class_name": str(
                        raw_item.get("class") or raw_item.get("class_name") or "unknown"
                    )[:80],
                    "class_id": raw_class_id if raw_class_id is not None else -1,
                    "category_group": str(raw_item.get("category_group") or "other")[:32],
                    "confidence": confidence if confidence is not None else 0.0,
                    "decision": item_decision,
                    "filter_reasons_json": _json_dump(_as_list(raw_item.get("filter_reasons"))),
                    "bbox_json": _json_dump(_as_dict(raw_item.get("bbox"))),
                    "bbox_pixels_json": _json_dump(_as_dict(raw_item.get("bbox_pixels"))),
                    "bbox_normalized_json": _json_dump(
                        _as_dict(raw_item.get("bbox_normalized"))
                    ),
                    "bbox_source_pixels_json": _json_dump(
                        _as_list(raw_item.get("bbox_source_pixels"))
                    ),
                    "centroid_source_pixels_json": _json_dump(
                        _as_list(raw_item.get("centroid_source_pixels"))
                    ),
                    "centroid_normalized_json": _json_dump(
                        _as_dict(raw_item.get("centroid_normalized"))
                    ),
                    "area_ratio": _area_ratio(raw_item, image_width, image_height),
                    "image_width": image_width,
                    "image_height": image_height,
                    "created_at": stamp,
                }
            )

    run = {
        "id": run_id,
        "schema_version": DETECTION_EVIDENCE_SCHEMA_VERSION,
        "scope": scope,
        "session_id": session_id,
        "batch_id": batch_id,
        "asset_id": asset_id,
        "job_id": job_id,
        "job_attempt": job_attempt,
        "status": status,
        "pipeline_version": pipeline_version[:32],
        "model_id": model_id,
        "model_version": model_version,
        "model_name": model_name,
        "artifact_sha256": artifact_sha256,
        "device": device,
        "duration_ms": duration_ms,
        "counts_json": _json_dump(counts),
        "accounting_json": _json_dump(accounting),
        "thresholds_json": _json_dump(_as_dict(payload.get("thresholds"))),
        "preprocessing_json": _json_dump(preprocessing),
        "provenance_json": _json_dump(provenance),
        "readiness_json": _json_dump(readiness),
        "class_coverage_json": _json_dump(_as_dict(payload.get("class_coverage"))),
        "coordinate_space": payload.get("coordinate_space")
        if isinstance(payload.get("coordinate_space"), str)
        else None,
        "canonical_coordinate_space": payload.get("canonical_coordinate_space")
        if isinstance(payload.get("canonical_coordinate_space"), str)
        else None,
        "bbox_format_json": _json_dump(_as_list(payload.get("bbox_format"))),
        "coordinate_note": payload.get("coordinate_note")
        if isinstance(payload.get("coordinate_note"), str)
        else None,
        "detection_id_scheme": payload.get("detection_id_scheme")
        if isinstance(payload.get("detection_id_scheme"), str)
        else None,
        "identity_scope": payload.get("identity_scope")
        if isinstance(payload.get("identity_scope"), str)
        else None,
        "limitations_json": _json_dump(_as_list(payload.get("limitations"))),
        "note": payload.get("note") if isinstance(payload.get("note"), str) else None,
        "error": error,
        "error_code": error_code[:64] if error_code else None,
        "created_at": stamp,
        "updated_at": stamp,
    }
    return {"run": run, "objects": objects}


def run_record(row) -> DetectionRunRecord:
    return DetectionRunRecord(
        seq=row.seq,
        id=row.id,
        schema_version=row.schema_version,
        scope=row.scope,
        session_id=row.session_id,
        batch_id=row.batch_id,
        asset_id=row.asset_id,
        job_id=row.job_id,
        job_attempt=row.job_attempt,
        status=row.status,
        pipeline_version=row.pipeline_version,
        model_id=row.model_id,
        model_version=row.model_version,
        model_name=row.model_name,
        artifact_sha256=row.artifact_sha256,
        device=row.device,
        duration_ms=row.duration_ms,
        counts=_json_dict(row.counts_json),
        accounting=_json_dict(row.accounting_json),
        thresholds=_json_dict(row.thresholds_json),
        preprocessing=_json_dict(row.preprocessing_json),
        model_provenance=_json_dict(row.provenance_json),
        readiness=_json_dict(row.readiness_json),
        class_coverage=_json_dict(row.class_coverage_json),
        coordinate_space=row.coordinate_space,
        canonical_coordinate_space=row.canonical_coordinate_space,
        bbox_format=_json_list(row.bbox_format_json),
        coordinate_note=row.coordinate_note,
        detection_id_scheme=row.detection_id_scheme,
        identity_scope=row.identity_scope,
        limitations=_json_list(row.limitations_json),
        note=row.note,
        error=row.error,
        error_code=row.error_code,
        created_at=_parse(row.created_at),
        updated_at=_parse(row.updated_at),
    )


def object_record(row, run: DetectionRunRecord) -> DetectionObjectRecord:
    return DetectionObjectRecord(
        seq=row.seq,
        id=row.id,
        run_id=row.detection_run_id,
        detection_id=row.detection_id,
        asset_id=row.asset_id,
        session_id=run.session_id,
        batch_id=run.batch_id,
        scope=run.scope,
        schema_version=run.schema_version,
        model_id=run.model_id,
        model_version=run.model_version,
        model_name=run.model_name,
        pipeline_version=run.pipeline_version,
        status=run.status,
        decision=row.decision,
        filter_reasons=_json_list(row.filter_reasons_json),
        class_name=row.class_name,
        class_id=row.class_id,
        category_group=row.category_group,
        confidence=row.confidence,
        bbox=_json_dict(row.bbox_json),
        bbox_pixels=_json_dict(row.bbox_pixels_json),
        bbox_normalized=_json_dict(row.bbox_normalized_json),
        bbox_source_pixels=_json_list(row.bbox_source_pixels_json),
        centroid_source_pixels=_json_list(row.centroid_source_pixels_json),
        centroid_normalized=_json_dict(row.centroid_normalized_json),
        area_ratio=row.area_ratio,
        image_width=row.image_width,
        image_height=row.image_height,
        preprocessing=run.preprocessing,
        model_provenance=run.model_provenance,
        readiness=run.readiness,
        error=run.error,
        error_code=run.error_code,
        created_at=_parse(row.created_at),
    )
