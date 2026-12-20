from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.services.detection_evidence import (
    DETECTION_EVIDENCE_SCHEMA_VERSION,
    DetectionObjectRecord,
    DetectionRunRecord,
)


class DetectionObjectOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    run_id: str
    detection_id: str
    asset_id: str
    session_id: str | None = None
    batch_id: str | None = None
    scope: str
    schema_version: str
    status: str
    pipeline_version: str
    model_id: str
    model_version: str
    model_name: str | None = None
    decision: str
    filter_reasons: list[str] = Field(default_factory=list)
    class_name: str
    class_label: str = Field(alias="class", serialization_alias="class")
    class_id: int
    category_group: str
    confidence: float
    bbox: dict = Field(default_factory=dict)
    bbox_pixels: dict = Field(default_factory=dict)
    bbox_normalized: dict = Field(default_factory=dict)
    bbox_source_pixels: list[float] = Field(default_factory=list)
    centroid_source_pixels: list[float] = Field(default_factory=list)
    centroid_normalized: dict = Field(default_factory=dict)
    area_ratio: float | None = None
    image_width: int | None = None
    image_height: int | None = None
    preprocessing: dict = Field(default_factory=dict)
    model_provenance: dict = Field(default_factory=dict)
    readiness: dict = Field(default_factory=dict)
    error: str | None = None
    error_code: str | None = None
    created_at: datetime


class DetectionRunOut(BaseModel):
    id: str
    schema_version: str
    scope: str
    session_id: str | None = None
    batch_id: str | None = None
    asset_id: str
    job_id: str | None = None
    job_attempt: int | None = None
    status: str
    pipeline_version: str
    model: str
    model_id: str
    model_version: str
    model_name: str | None = None
    artifact_sha256: str | None = None
    device: str | None = None
    duration_ms: int | None = None
    counts: dict = Field(default_factory=dict)
    accounting: dict = Field(default_factory=dict)
    thresholds: dict = Field(default_factory=dict)
    preprocessing: dict = Field(default_factory=dict)
    model_provenance: dict = Field(default_factory=dict)
    readiness: dict = Field(default_factory=dict)
    class_coverage: dict = Field(default_factory=dict)
    coordinate_space: str | None = None
    canonical_coordinate_space: str | None = None
    bbox_format: list = Field(default_factory=list)
    coordinate_note: str | None = None
    detection_id_scheme: str | None = None
    identity_scope: str | None = None
    limitations: list = Field(default_factory=list)
    note: str | None = None
    error: str | None = None
    error_code: str | None = None
    created_at: datetime
    updated_at: datetime


class DetectionRunSummary(BaseModel):
    id: str
    schema_version: str
    scope: str
    session_id: str | None = None
    batch_id: str | None = None
    asset_id: str
    job_id: str | None = None
    job_attempt: int | None = None
    status: str
    pipeline_version: str
    model: str
    model_id: str
    model_version: str
    model_name: str | None = None
    device: str | None = None
    duration_ms: int | None = None
    counts: dict = Field(default_factory=dict)
    accounting: dict = Field(default_factory=dict)
    readiness: dict = Field(default_factory=dict)
    error: str | None = None
    error_code: str | None = None
    created_at: datetime
    is_latest: bool = False


class DetectionRunListResponse(BaseModel):
    schema_version: str = DETECTION_EVIDENCE_SCHEMA_VERSION
    scope: str
    session_id: str | None = None
    batch_id: str | None = None
    asset_id: str
    latest_run_id: str | None = None
    total: int
    items: list[DetectionRunSummary] = Field(default_factory=list)


class DetectionEvidenceResponse(BaseModel):
    schema_version: str = DETECTION_EVIDENCE_SCHEMA_VERSION
    scope: str
    session_id: str | None = None
    batch_id: str | None = None
    asset_id: str
    selected_run_id: str
    latest_run_id: str | None = None
    run: DetectionRunOut
    detections: list[DetectionObjectOut] = Field(default_factory=list)
    filtered_detections: list[DetectionObjectOut] = Field(default_factory=list)


def run_out(record: DetectionRunRecord) -> DetectionRunOut:
    return DetectionRunOut(
        id=record.id,
        schema_version=record.schema_version,
        scope=record.scope,
        session_id=record.session_id,
        batch_id=record.batch_id,
        asset_id=record.asset_id,
        job_id=record.job_id,
        job_attempt=record.job_attempt,
        status=record.status,
        pipeline_version=record.pipeline_version,
        model=record.model_id,
        model_id=record.model_id,
        model_version=record.model_version,
        model_name=record.model_name,
        artifact_sha256=record.artifact_sha256,
        device=record.device,
        duration_ms=record.duration_ms,
        counts=record.counts,
        accounting=record.accounting,
        thresholds=record.thresholds,
        preprocessing=record.preprocessing,
        model_provenance=record.model_provenance,
        readiness=record.readiness,
        class_coverage=record.class_coverage,
        coordinate_space=record.coordinate_space,
        canonical_coordinate_space=record.canonical_coordinate_space,
        bbox_format=record.bbox_format,
        coordinate_note=record.coordinate_note,
        detection_id_scheme=record.detection_id_scheme,
        identity_scope=record.identity_scope,
        limitations=record.limitations,
        note=record.note,
        error=record.error,
        error_code=record.error_code,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def run_summary(record: DetectionRunRecord, *, latest_id: str | None) -> DetectionRunSummary:
    return DetectionRunSummary(
        id=record.id,
        schema_version=record.schema_version,
        scope=record.scope,
        session_id=record.session_id,
        batch_id=record.batch_id,
        asset_id=record.asset_id,
        job_id=record.job_id,
        job_attempt=record.job_attempt,
        status=record.status,
        pipeline_version=record.pipeline_version,
        model=record.model_id,
        model_id=record.model_id,
        model_version=record.model_version,
        model_name=record.model_name,
        device=record.device,
        duration_ms=record.duration_ms,
        counts=record.counts,
        accounting=record.accounting,
        readiness=record.readiness,
        error=record.error,
        error_code=record.error_code,
        created_at=record.created_at,
        is_latest=latest_id is not None and record.id == latest_id,
    )


def object_out(record: DetectionObjectRecord) -> DetectionObjectOut:
    return DetectionObjectOut(
        id=record.id,
        run_id=record.run_id,
        detection_id=record.detection_id,
        asset_id=record.asset_id,
        session_id=record.session_id,
        batch_id=record.batch_id,
        scope=record.scope,
        schema_version=record.schema_version,
        status=record.status,
        pipeline_version=record.pipeline_version,
        model_id=record.model_id,
        model_version=record.model_version,
        model_name=record.model_name,
        decision=record.decision,
        filter_reasons=[str(reason) for reason in record.filter_reasons],
        class_name=record.class_name,
        class_label=record.class_name,
        class_id=record.class_id,
        category_group=record.category_group,
        confidence=record.confidence,
        bbox=record.bbox,
        bbox_pixels=record.bbox_pixels,
        bbox_normalized=record.bbox_normalized,
        bbox_source_pixels=record.bbox_source_pixels,
        centroid_source_pixels=record.centroid_source_pixels,
        centroid_normalized=record.centroid_normalized,
        area_ratio=record.area_ratio,
        image_width=record.image_width,
        image_height=record.image_height,
        preprocessing=record.preprocessing,
        model_provenance=record.model_provenance,
        readiness=record.readiness,
        error=record.error,
        error_code=record.error_code,
        created_at=record.created_at,
    )


def evidence_response(
    run: DetectionRunRecord,
    objects: list[DetectionObjectRecord],
    *,
    latest_id: str | None,
) -> DetectionEvidenceResponse:
    return DetectionEvidenceResponse(
        schema_version=DETECTION_EVIDENCE_SCHEMA_VERSION,
        scope=run.scope,
        session_id=run.session_id,
        batch_id=run.batch_id,
        asset_id=run.asset_id,
        selected_run_id=run.id,
        latest_run_id=latest_id,
        run=run_out(run),
        detections=[object_out(item) for item in objects if item.decision == "accepted"],
        filtered_detections=[object_out(item) for item in objects if item.decision == "filtered"],
    )
