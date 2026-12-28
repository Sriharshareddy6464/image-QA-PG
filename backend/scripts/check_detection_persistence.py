"""M3.3 persistent detection evidence, API integration and traceability checks.

Run isolated SQLite + live local pipeline checks (inside the backend container):

    PYTHONPATH=/app python scripts/check_detection_persistence.py

Add PostgreSQL store/migration checks (requires DATABASE_URL):

    python scripts/check_detection_persistence.py --postgres

Add live HTTP checks against a running backend (Compose Postgres):

    python scripts/check_detection_persistence.py \
        --postgres --base-url http://127.0.0.1:8000

The script uses the pinned local YOLOX-Nano ONNX artifact and CPU ONNX
Runtime only. It never calls external AI APIs and never downloads weights.
Failure-isolation checks monkeypatch in-process seams only.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import numpy as np
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import (  # noqa: E402
    CV_DETECTION_MODEL_ID,
    CV_DETECTION_MODEL_VERSION,
    CV_DETECTION_SHA256,
    CV_PIPELINE_VERSION,
    DATABASE_URL,
)
from app.models import DetectionRunRow  # noqa: E402
from app.services import batch_processing  # noqa: E402
from app.services import database  # noqa: E402
from app.services import detection_evidence  # noqa: E402
from app.services import stores as app_stores  # noqa: E402
from app.services.batches import BatchStore  # noqa: E402
from app.services.cv import detector  # noqa: E402
from app.services.cv import engine as cv_engine  # noqa: E402
from app.services.detection_evidence import (  # noqa: E402
    DETECTION_EVIDENCE_SCHEMA_VERSION,
)
from app.services.sessions import SessionStore  # noqa: E402

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "detection"
MULTI_FIXTURE = FIXTURE_DIR / "prod_multi_person_group.jpg"
INDOOR_FIXTURE = FIXTURE_DIR / "prod_indoor_environment.jpg"
OTS_FIXTURE = FIXTURE_DIR / "prod_ots_composition.jpg"
LEGACY_MODULES = {
    "opencv",
    "yolo",
    "segmentation",
    "classification",
    "ocr",
    "mediapipe",
    "depth",
}
RUN_INDEXES = {
    "idx_detection_runs_asset",
    "idx_detection_runs_session",
    "idx_detection_runs_batch",
    "idx_detection_runs_status",
    "uq_detection_runs_attempt",
}
OBJECT_INDEXES = {
    "idx_detection_objects_run",
    "idx_detection_objects_asset",
    "uq_detection_objects_run_detection",
}
RUN_COLUMNS = {
    "seq",
    "id",
    "schema_version",
    "scope",
    "session_id",
    "batch_id",
    "asset_id",
    "job_id",
    "job_attempt",
    "status",
    "pipeline_version",
    "model_id",
    "model_version",
    "model_name",
    "artifact_sha256",
    "device",
    "duration_ms",
    "counts_json",
    "accounting_json",
    "thresholds_json",
    "preprocessing_json",
    "provenance_json",
    "readiness_json",
    "class_coverage_json",
    "coordinate_space",
    "canonical_coordinate_space",
    "bbox_format_json",
    "coordinate_note",
    "detection_id_scheme",
    "identity_scope",
    "limitations_json",
    "note",
    "error",
    "error_code",
    "created_at",
    "updated_at",
}
OBJECT_COLUMNS = {
    "seq",
    "id",
    "detection_run_id",
    "asset_id",
    "detection_id",
    "class_name",
    "class_id",
    "category_group",
    "confidence",
    "decision",
    "filter_reasons_json",
    "bbox_json",
    "bbox_pixels_json",
    "bbox_normalized_json",
    "bbox_source_pixels_json",
    "centroid_source_pixels_json",
    "centroid_normalized_json",
    "area_ratio",
    "image_width",
    "image_height",
    "created_at",
}


class Runner:
    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0
        self.skipped = 0

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        if ok:
            self.passed += 1
            print(f"PASS  {name}" + (f" — {detail}" if detail else ""))
        else:
            self.failed += 1
            print(f"FAIL  {name}" + (f" — {detail}" if detail else ""))
        return bool(ok)

    def skip(self, name: str, reason: str) -> None:
        self.skipped += 1
        print(f"SKIP  {name} — {reason}")

    def summary(self) -> int:
        print()
        print(
            f"{self.passed} passed, {self.failed} failed, {self.skipped} skipped."
        )
        if self.failed:
            print("Detection persistence checks failed.")
            return 1
        print("All detection persistence checks passed.")
        return 0


class patched:
    def __init__(self, obj, **values):
        self.obj = obj
        self.values = values
        self.old = {}

    def __enter__(self):
        for key, value in self.values.items():
            self.old[key] = getattr(self.obj, key)
            setattr(self.obj, key, value)
        return self

    def __exit__(self, *exc):
        for key, value in self.old.items():
            setattr(self.obj, key, value)


def jpeg_blank() -> bytes:
    import cv2

    image = np.full((96, 96, 3), 255, dtype=np.uint8)
    ok, buffer = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    if not ok:
        raise RuntimeError("Could not encode blank fixture")
    return buffer.tobytes()


def normalize(value):
    return value.strip().lower()


def check_schema(runner: Runner, label: str, url: str) -> None:
    engine = database.get_engine(url)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    runner.check(
        f"{label}: detection tables exist",
        {"detection_runs", "detection_objects"} <= tables,
    )
    if "detection_runs" not in tables or "detection_objects" not in tables:
        return
    with engine.connect() as connection:
        version = connection.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar()
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    alembic_cfg = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
    alembic_cfg.set_main_option(
        "script_location", str(Path(__file__).resolve().parent.parent / "alembic")
    )
    expected_head = ScriptDirectory.from_config(alembic_cfg).get_current_head()
    runner.check(
        f"{label}: Alembic head is {expected_head}",
        version == expected_head,
        str(version),
    )
    run_columns = {column["name"] for column in inspector.get_columns("detection_runs")}
    object_columns = {column["name"] for column in inspector.get_columns("detection_objects")}
    runner.check(
        f"{label}: detection_runs columns match migration/model",
        RUN_COLUMNS <= run_columns,
        str(sorted(RUN_COLUMNS - run_columns)),
    )
    runner.check(
        f"{label}: detection_objects columns match migration/model",
        OBJECT_COLUMNS <= object_columns,
        str(sorted(OBJECT_COLUMNS - object_columns)),
    )
    run_indexes = {index["name"] for index in inspector.get_indexes("detection_runs")}
    object_indexes = {index["name"] for index in inspector.get_indexes("detection_objects")}
    runner.check(
        f"{label}: run indexes present (incl. unique attempt key)",
        RUN_INDEXES <= run_indexes,
        str(sorted(RUN_INDEXES - run_indexes)),
    )
    runner.check(
        f"{label}: object indexes present (incl. run/detection uniqueness)",
        OBJECT_INDEXES <= object_indexes,
        str(sorted(OBJECT_INDEXES - object_indexes)),
    )
    run_unique = {
        index["name"]
        for index in inspector.get_indexes("detection_runs")
        if index.get("unique")
    }
    object_unique = {
        index["name"]
        for index in inspector.get_indexes("detection_objects")
        if index.get("unique")
    }
    runner.check(
        f"{label}: unique indexes enforce attempt and object identity",
        {"uq_detection_runs_attempt", "uq_detection_objects_run_detection"}
        <= (run_unique | object_unique),
    )
    run_fks = inspector.get_foreign_keys("detection_runs")
    object_fks = inspector.get_foreign_keys("detection_objects")
    run_targets = {fk["referred_table"] for fk in run_fks}
    object_targets = {fk["referred_table"] for fk in object_fks}
    runner.check(
        f"{label}: foreign keys link runs to sessions/batches and objects to runs",
        {"sessions", "batches"} <= run_targets and "detection_runs" in object_targets,
    )
    run_cascade = {
        fk["referred_table"]: normalize(
            str((fk.get("options") or {}).get("ondelete") or "")
        )
        for fk in run_fks
    }
    object_cascade = {
        fk["referred_table"]: normalize(
            str((fk.get("options") or {}).get("ondelete") or "")
        )
        for fk in object_fks
    }
    runner.check(
        f"{label}: foreign keys declare ON DELETE CASCADE",
        run_cascade.get("sessions") == "cascade"
        and run_cascade.get("batches") == "cascade"
        and object_cascade.get("detection_runs") == "cascade",
        f"runs={run_cascade}, objects={object_cascade}",
    )


def check_query_result(runner: Runner) -> dict | None:
    data = MULTI_FIXTURE.read_bytes()
    result = cv_engine.analyze_image(
        data, context={"source": "query", "category": "mastershot", "mime_type": "image/jpeg"}
    )
    detections = result.get("detections") or {}
    ok = result.get("status") == "ok" and detections.get("status") == "ok"
    runner.check(
        "live detector produces accepted and filtered candidates for persistence",
        ok
        and detections.get("counts", {}).get("person", 0) >= 2
        and detections.get("counts", {}).get("filtered", 0) >= 1,
        f"status={detections.get('status')} counts={detections.get('counts')}",
    )
    return result if ok else None


def validate_persisted_run(
    runner: Runner,
    label: str,
    run,
    objects,
    source_payload: dict,
    *,
    scope: str,
    session_id: str | None,
    batch_id: str | None,
    asset_id: str,
) -> None:
    runner.check(
        f"{label}: run metadata preserves M3.2 contract",
        run.schema_version == DETECTION_EVIDENCE_SCHEMA_VERSION
        and run.scope == scope
        and run.session_id == session_id
        and run.batch_id == batch_id
        and run.asset_id == asset_id
        and run.status == source_payload.get("status")
        and run.model_id == (source_payload.get("model") or CV_DETECTION_MODEL_ID)
        and run.model_version == CV_DETECTION_MODEL_VERSION
        and run.pipeline_version == CV_PIPELINE_VERSION
        and run.counts == (source_payload.get("counts") or {})
        and run.accounting == (source_payload.get("accounting") or {})
        and run.thresholds == (source_payload.get("thresholds") or {})
        and run.coordinate_space == source_payload.get("coordinate_space")
        and run.canonical_coordinate_space
        == source_payload.get("canonical_coordinate_space")
        and run.bbox_format == source_payload.get("bbox_format"),
        f"{run.status} {run.model_id} {run.counts}",
    )
    provenance = source_payload.get("model_provenance") or {}
    runner.check(
        f"{label}: run provenance/readiness/preprocessing persisted",
        run.artifact_sha256 == (provenance.get("sha256") or CV_DETECTION_SHA256)
        and run.model_provenance == provenance
        and run.readiness.get("status") == provenance.get("readiness")
        and run.readiness.get("checks") == (provenance.get("checks") or {})
        and isinstance(run.preprocessing, dict)
        and bool(run.preprocessing),
    )
    accepted = [item for item in objects if item.decision == "accepted"]
    filtered = [item for item in objects if item.decision == "filtered"]
    accepted_source = source_payload.get("detections") or []
    filtered_source = source_payload.get("filtered_detections") or []
    runner.check(
        f"{label}: accepted and filtered objects persisted separately",
        len(accepted) == len(accepted_source)
        and len(filtered) == len(filtered_source)
        and len(objects) == len(accepted_source) + len(filtered_source),
        f"accepted={len(accepted)} filtered={len(filtered)}",
    )
    runner.check(
        f"{label}: detection IDs are unique and ordered",
        len({item.detection_id for item in objects}) == len(objects)
        and [item.detection_id for item in objects]
        == sorted(item.detection_id for item in objects),
    )
    if accepted_source:
        first = accepted[0]
        source = accepted_source[0]
        runner.check(
            f"{label}: accepted object preserves coordinate and class fields",
            first.detection_id == source.get("detection_id")
            and first.class_name == source.get("class")
            and first.class_id == source.get("class_id")
            and first.category_group == source.get("category_group")
            and abs(first.confidence - float(source.get("confidence"))) < 1e-9
            and first.bbox == source.get("bbox")
            and first.bbox_pixels == source.get("bbox_pixels")
            and first.bbox_normalized == source.get("bbox_normalized")
            and first.bbox_source_pixels == source.get("bbox_source_pixels")
            and first.centroid_source_pixels == source.get("centroid_source_pixels")
            and first.centroid_normalized == source.get("centroid_normalized")
            and first.image_width == source.get("image_width")
            and first.image_height == source.get("image_height")
            and first.status == run.status
            and first.asset_id == asset_id
            and first.session_id == session_id
            and first.batch_id == batch_id
            and first.model_id == run.model_id
            and first.pipeline_version == run.pipeline_version
            and first.model_provenance == source_payload.get("model_provenance")
            and first.preprocessing == run.preprocessing,
        )
        normalized = source.get("bbox_normalized") or {}
        expected_area = round(
            max(0.0, normalized.get("x_max", 0.0) - normalized.get("x_min", 0.0))
            * max(0.0, normalized.get("y_max", 0.0) - normalized.get("y_min", 0.0)),
            4,
        )
        runner.check(
            f"{label}: area ratio derived from normalized source bbox",
            first.area_ratio is not None
            and abs(first.area_ratio - expected_area) < 1e-3,
            f"{first.area_ratio} vs {expected_area}",
        )
    if filtered_source:
        reason_source = filtered_source[0]
        first_filtered = filtered[0]
        runner.check(
            f"{label}: filtered object keeps filter decision and reasons",
            first_filtered.decision == "filtered"
            and first_filtered.filter_reasons == reason_source.get("filter_reasons")
            and first_filtered.class_name == reason_source.get("class"),
        )


def check_store_core(
    runner: Runner,
    label: str,
    batch_store: BatchStore,
    session_store: SessionStore,
    live_result: dict | None,
    url: str,
) -> None:
    fixture_bytes = MULTI_FIXTURE.read_bytes()
    session = session_store.create()
    other_session = session_store.create()
    created_sessions = [session.id, other_session.id]
    created_batches: list[str] = []
    try:
        asset = session_store.add_asset(
            session,
            role="mastershot",
            filename="multi.jpg",
            mime_type="image/jpeg",
            data=fixture_bytes,
        )
        other_asset = session_store.add_asset(
            other_session,
            role="mastershot",
            filename="other.jpg",
            mime_type="image/jpeg",
            data=fixture_bytes,
        )
        payload = (live_result or {}).get("detections")
        if payload is None:
            # Synthetic M3.2-contract payload for degraded environments; live
            # detector checks cover real payload validation separately.
            payload = detector.empty_result(status="ok")
        prepared = detection_evidence.prepare_detection_run(
            live_result
            if live_result is not None
            else {"status": "ok", "detections": payload, "engine": {"pipeline_version": CV_PIPELINE_VERSION}},
            scope="query",
            asset_id=asset.id,
            session_id=session.id,
            job_id="jobcore1",
            job_attempt=1,
        )
        run = batch_store.save_detection_run(prepared)
        objects = batch_store.list_detection_objects(run)
        validate_persisted_run(
            runner,
            label,
            run,
            objects,
            payload,
            scope="query",
            session_id=session.id,
            batch_id=None,
            asset_id=asset.id,
        )

        # ownership rejection
        runner.check(
            f"{label}: wrong session ownership rejected on save",
            _raises(
                ValueError,
                lambda: batch_store.save_detection_run(
                    detection_evidence.prepare_detection_run(
                        {"status": "ok", "detections": payload},
                        scope="query",
                        asset_id=asset.id,
                        session_id=other_session.id,
                        job_id="bad-owner",
                        job_attempt=1,
                    )
                ),
            ),
        )
        runner.check(
            f"{label}: unknown asset rejected on save",
            _raises(
                ValueError,
                lambda: batch_store.save_detection_run(
                    detection_evidence.prepare_detection_run(
                        {"status": "ok", "detections": payload},
                        scope="query",
                        asset_id="missingasset",
                        session_id=session.id,
                        job_id="bad-asset",
                        job_attempt=1,
                    )
                ),
            ),
        )
        runner.check(
            f"{label}: scope/parent mismatch rejected on save",
            _raises(
                ValueError,
                lambda: batch_store.save_detection_run(
                    detection_evidence.prepare_detection_run(
                        {"status": "ok", "detections": payload},
                        scope="batch",
                        asset_id=asset.id,
                        batch_id=None,
                        job_id="bad-scope",
                        job_attempt=1,
                    )
                ),
            ),
        )

        # duplicate attempt idempotency and new attempt history
        same = batch_store.save_detection_run(prepared)
        runs_after_same, total_after_same = batch_store.list_detection_runs(
            scope="query", asset_id=asset.id, session_id=session.id
        )
        runner.check(
            f"{label}: repeated save for same job attempt is idempotent",
            same.id == run.id and total_after_same == 1,
            f"total={total_after_same}",
        )
        attempt2 = batch_store.save_detection_run(
            detection_evidence.prepare_detection_run(
                {"status": "ok", "detections": payload},
                scope="query",
                asset_id=asset.id,
                session_id=session.id,
                job_id="jobcore1",
                job_attempt=2,
            )
        )
        attempt3 = batch_store.save_detection_run(
            detection_evidence.prepare_detection_run(
                {"status": "ok", "detections": payload},
                scope="query",
                asset_id=asset.id,
                session_id=session.id,
                job_id="jobcore2",
                job_attempt=1,
            )
        )
        runs, total = batch_store.list_detection_runs(
            scope="query", asset_id=asset.id, session_id=session.id
        )
        latest = batch_store.latest_detection_run(
            scope="query", asset_id=asset.id, session_id=session.id
        )
        runner.check(
            f"{label}: new attempts create immutable historical runs newest-first",
            total == 3
            and [item.id for item in runs] == [attempt3.id, attempt2.id, run.id]
            and latest is not None
            and latest.id == attempt3.id
            and len({item.id for item in runs}) == 3,
        )
        old = batch_store.get_detection_run(
            run.id, scope="query", asset_id=asset.id, session_id=session.id
        )
        wrong_parent = batch_store.get_detection_run(
            run.id, scope="query", asset_id=other_asset.id, session_id=other_session.id
        )
        runner.check(
            f"{label}: historical run lookup enforces asset and parent association",
            old is not None and old.id == run.id and old.job_attempt == 1 and wrong_parent is None,
        )
        runner.check(
            f"{label}: accepted-only and filtered-only object queries work",
            len(batch_store.list_detection_objects(run, decision="accepted"))
            == len(payload.get("detections") or [])
            and len(batch_store.list_detection_objects(run, decision="filtered"))
            == len(payload.get("filtered_detections") or []),
        )

        # failed, disabled, missing and empty detection honesty
        failed_run = batch_store.save_detection_run(
            detection_evidence.prepare_detection_run(
                {"status": "failed", "error": "visual analysis failed", "error_code": "analysis_failed"},
                scope="query",
                asset_id=asset.id,
                session_id=session.id,
                job_id="jobfailed",
                job_attempt=1,
            )
        )
        disabled_run = batch_store.save_detection_run(
            detection_evidence.prepare_detection_run(
                {"status": "failed", "error": "Local computer vision is disabled (CV_ENABLED=false)."},
                scope="query",
                asset_id=asset.id,
                session_id=session.id,
                job_id="jobdisabled",
                job_attempt=1,
                cv_enabled=False,
            )
        )
        missing_run = batch_store.save_detection_run(
            detection_evidence.prepare_detection_run(
                {"status": "ok", "engine": {"pipeline_version": CV_PIPELINE_VERSION}},
                scope="query",
                asset_id=asset.id,
                session_id=session.id,
                job_id="jobmissing",
                job_attempt=1,
            )
        )
        failed_payload = detector.empty_result(
            status="failed", error="forced detector failure", error_code="detector_exception"
        )
        stage_failed_run = batch_store.save_detection_run(
            detection_evidence.prepare_detection_run(
                {
                    "status": "ok",
                    "engine": {"pipeline_version": CV_PIPELINE_VERSION},
                    "detections": failed_payload,
                },
                scope="query",
                asset_id=asset.id,
                session_id=session.id,
                job_id="jobstagefail",
                job_attempt=1,
            )
        )
        empty_ok_payload = detector.empty_result(status="ok")
        empty_run = batch_store.save_detection_run(
            detection_evidence.prepare_detection_run(
                {
                    "status": "ok",
                    "engine": {"pipeline_version": CV_PIPELINE_VERSION},
                    "detections": empty_ok_payload,
                },
                scope="query",
                asset_id=asset.id,
                session_id=session.id,
                job_id="jobempty",
                job_attempt=1,
            )
        )
        runner.check(
            f"{label}: failed/disabled/missing/empty runs stay honest and empty",
            failed_run.status == "failed"
            and failed_run.error_code == "analysis_failed"
            and disabled_run.status == "disabled"
            and disabled_run.error_code == "cv_disabled"
            and missing_run.status == "failed"
            and missing_run.error_code == "detection_evidence_missing"
            and stage_failed_run.status == "failed"
            and stage_failed_run.error_code == "detector_exception"
            and empty_run.status == "ok"
            and empty_run.counts.get("total") == 0
            and not batch_store.list_detection_objects(failed_run)
            and not batch_store.list_detection_objects(empty_run),
        )

        # transaction rollback on flush failure
        broken = detection_evidence.prepare_detection_run(
            {
                "status": "ok",
                "engine": {"pipeline_version": CV_PIPELINE_VERSION},
                "detections": {
                    **payload,
                    "detections": [
                        copy.deepcopy(item) for item in (payload.get("detections") or [])
                    ],
                },
            },
            scope="query",
            asset_id=asset.id,
            session_id=session.id,
            job_id="jobtransaction",
            job_attempt=1,
        )
        if broken["objects"]:
            broken["objects"][0]["detection_id"] = "dup_same"
            broken["objects"].append(copy.deepcopy(broken["objects"][0]))
            rollback_run_id = broken["run"]["id"]
            rollback_failed = _raises_sqlalchemy(lambda: batch_store.save_detection_run(broken))
            rolled_back = batch_store.get_detection_run(
                rollback_run_id, scope="query", asset_id=asset.id, session_id=session.id
            )
            runner.check(
                f"{label}: failed object insert rolls back whole run transaction",
                rollback_failed and rolled_back is None,
            )
        else:
            runner.skip(f"{label}: transaction rollback check", "live payload has no detections")

        # PostgreSQL FK rejection check and queryable JSON
        if url.startswith("postgres"):
            engine = database.get_engine(url)
            fk_failed = False
            try:
                with engine.begin() as connection:
                    connection.execute(
                        text(
                            "INSERT INTO detection_runs (id, schema_version, scope, session_id, "
                            "asset_id, status, pipeline_version, model_id, model_version, "
                            "created_at, updated_at) VALUES (:id, :schema, 'query', 'nosuchsession', "
                            ":asset, 'ok', '1.1', '', '', :stamp, :stamp)"
                        ),
                        {
                            "id": uuid.uuid4().hex[:12],
                            "schema": DETECTION_EVIDENCE_SCHEMA_VERSION,
                            "asset": asset.id,
                            "stamp": "2026-01-01T00:00:00+00:00",
                        },
                    )
            except SQLAlchemyError:
                fk_failed = True
            with engine.connect() as connection:
                json_person = connection.execute(
                    text(
                        "SELECT (counts_json::jsonb ->> 'person')::int FROM detection_runs "
                        "WHERE id = :id"
                    ),
                    {"id": run.id},
                ).scalar()
            runner.check(
                f"{label}: PostgreSQL enforces FK integrity and Text JSON is queryable",
                fk_failed and json_person == payload.get("counts", {}).get("person"),
                f"fk_failed={fk_failed} person={json_person}",
            )

        # concurrency on different assets and same attempt
        extra_assets = [
            session_store.add_asset(
                session,
                role="mastershot",
                filename=f"concurrent-{index}.jpg",
                mime_type="image/jpeg",
                data=fixture_bytes,
            )
            for index in range(3)
        ]
        prepared_concurrent = [
            detection_evidence.prepare_detection_run(
                live_result
                if live_result is not None
                else {"status": "ok", "detections": payload},
                scope="query",
                asset_id=item.id,
                session_id=session.id,
                job_id=f"jobconc{index}",
                job_attempt=1,
            )
            for index, item in enumerate(extra_assets)
        ]
        with ThreadPoolExecutor(max_workers=3) as pool:
            saved = list(pool.map(batch_store.save_detection_run, prepared_concurrent))
        concurrent_ok = len({item.id for item in saved}) == 3 and all(
            batch_store.latest_detection_run(
                scope="query", asset_id=item.id, session_id=session.id
            ).id
            == saved[index].id
            for index, item in enumerate(extra_assets)
        )
        duplicate_prepared = detection_evidence.prepare_detection_run(
            live_result
            if live_result is not None
            else {"status": "ok", "detections": payload},
            scope="query",
            asset_id=extra_assets[0].id,
            session_id=session.id,
            job_id="jobdupconc",
            job_attempt=1,
        )
        with ThreadPoolExecutor(max_workers=2) as pool:
            duplicates = list(
                pool.map(lambda _: batch_store.save_detection_run(duplicate_prepared), range(2))
            )
        dup_runs, dup_total = batch_store.list_detection_runs(
            scope="query", asset_id=extra_assets[0].id, session_id=session.id
        )
        runner.check(
            f"{label}: concurrent analysis of different assets and same-attempt dedupe",
            concurrent_ok
            and duplicates[0].id == duplicates[1].id
            and sum(1 for item in dup_runs if item.job_id == "jobdupconc") == 1,
            f"dup_total={dup_total}",
        )

        # cleanup via delete filters and DB cascade
        removed = batch_store.delete_detection_runs(
            scope="query", session_id=session.id, asset_id=asset.id
        )
        remaining_asset_runs = batch_store.list_detection_runs(
            scope="query", asset_id=asset.id, session_id=session.id
        )[1]
        other_asset_kept = (
            batch_store.latest_detection_run(
                scope="query", asset_id=extra_assets[0].id, session_id=session.id
            )
            is not None
        )
        runner.check(
            f"{label}: asset-scoped cleanup removes only that asset's runs",
            removed >= 1 and remaining_asset_runs == 0 and other_asset_kept,
        )

        cascade_session = session_store.create()
        created_sessions.append(cascade_session.id)
        cascade_asset = session_store.add_asset(
            cascade_session,
            role="mastershot",
            filename="cascade.jpg",
            mime_type="image/jpeg",
            data=fixture_bytes,
        )
        cascade_run = batch_store.save_detection_run(
            detection_evidence.prepare_detection_run(
                live_result if live_result is not None else {"status": "ok", "detections": payload},
                scope="query",
                asset_id=cascade_asset.id,
                session_id=cascade_session.id,
                job_id="jobcascade",
                job_attempt=1,
            )
        )
        session_store.delete(cascade_session.id)
        created_sessions.remove(cascade_session.id)
        cascade_gone = (
            batch_store.get_detection_run(
                cascade_run.id,
                scope="query",
                asset_id=cascade_asset.id,
                session_id=cascade_session.id,
            )
            is None
        )
        with database.get_engine(url).connect() as connection:
            orphan_objects = connection.execute(
                text(
                    "SELECT count(*) FROM detection_objects WHERE detection_run_id = :id"
                ),
                {"id": cascade_run.id},
            ).scalar()
        runner.check(
            f"{label}: deleting session row cascades to runs and objects",
            cascade_gone and orphan_objects == 0,
        )

        # batch parent ownership and cleanup paths
        batch_state = batch_store.create()
        created_batches.append(batch_state.id)
        batch_asset = batch_store.add_asset(
            batch_state,
            category="mastershot_images",
            kind="mastershot_image",
            original_filename="multi.jpg",
            ext=".jpg",
            mime_type="image/jpeg",
            data=fixture_bytes,
        )
        batch_asset2 = batch_store.add_asset(
            batch_state,
            category="mastershot_images",
            kind="mastershot_image",
            original_filename="indoor.jpg",
            ext=".jpg",
            mime_type="image/jpeg",
            data=fixture_bytes,
        )
        batch_run = batch_store.save_detection_run(
            detection_evidence.prepare_detection_run(
                live_result if live_result is not None else {"status": "ok", "detections": payload},
                scope="batch",
                asset_id=batch_asset.id,
                batch_id=batch_state.id,
                job_id="jobbatchcore",
                job_attempt=1,
            )
        )
        batch_run2 = batch_store.save_detection_run(
            detection_evidence.prepare_detection_run(
                live_result if live_result is not None else {"status": "ok", "detections": payload},
                scope="batch",
                asset_id=batch_asset2.id,
                batch_id=batch_state.id,
                job_id="jobbatchcore2",
                job_attempt=1,
            )
        )
        validate_persisted_run(
            runner,
            f"{label} batch",
            batch_run,
            batch_store.list_detection_objects(batch_run),
            live_result["detections"] if live_result is not None else payload,
            scope="batch",
            session_id=None,
            batch_id=batch_state.id,
            asset_id=batch_asset.id,
        )
        runner.check(
            f"{label}: batch run rejects query asset ownership",
            _raises(
                ValueError,
                lambda: batch_store.save_detection_run(
                    detection_evidence.prepare_detection_run(
                        live_result if live_result is not None else {"status": "ok", "detections": payload},
                        scope="batch",
                        asset_id=asset.id,
                        batch_id=batch_state.id,
                        job_id="badbatchowner",
                        job_attempt=1,
                    )
                ),
            ),
        )
        removed_asset = batch_store.remove_asset(batch_state, batch_asset2.id)
        asset2_runs = batch_store.list_detection_runs(
            scope="batch", asset_id=batch_asset2.id, batch_id=batch_state.id
        )[1]
        asset1_kept = (
            batch_store.get_detection_run(
                batch_run.id, scope="batch", asset_id=batch_asset.id, batch_id=batch_state.id
            )
            is not None
        )
        runner.check(
            f"{label}: removing batch asset clears its runs and keeps siblings",
            removed_asset and asset2_runs == 0 and asset1_kept,
        )
        batch_store.delete(batch_state.id)
        created_batches.remove(batch_state.id)
        with database.get_engine(url).connect() as connection:
            batch_runs_left = connection.execute(
                text("SELECT count(*) FROM detection_runs WHERE batch_id = :bid"),
                {"bid": batch_state.id},
            ).scalar()
        runner.check(
            f"{label}: deleting batch clears persisted detection history",
            batch_runs_left == 0,
            f"left={batch_runs_left}",
        )
        runner.check(
            f"{label}: batch run history lookup mis-scoped returns None",
            batch_store.get_detection_run(
                batch_run.id, scope="batch", asset_id=batch_asset.id, batch_id="missingbatch"
            )
            is None,
        )
    finally:
        for batch_id in created_batches:
            try:
                batch_store.delete(batch_id)
            except Exception:
                pass
        for session in created_sessions:
            try:
                batch_store.delete_detection_runs(scope="query", session_id=session)
                session_store.delete(session)
            except Exception:
                pass


def check_worker_flows(
    runner: Runner, sqlite_url: str, root: Path, live_result: dict | None
) -> None:
    worker_root = root / "worker"
    worker_batch = BatchStore(worker_root / "batches", db_path=root / "imgqa.db")
    worker_session = SessionStore(worker_root / "sessions", db_path=root / "imgqa.db")
    fixture_bytes = MULTI_FIXTURE.read_bytes()
    ots_bytes = OTS_FIXTURE.read_bytes()
    try:
        with patched(app_stores, batch_store=worker_batch, session_store=worker_session):
            # Query success through the real worker path
            session = worker_session.create()
            worker_session.set_prompt(session, "preserve this prompt")
            asset = worker_session.add_asset(
                session,
                role="mastershot",
                filename="multi.jpg",
                mime_type="image/jpeg",
                data=fixture_bytes,
            )
            analysis = worker_batch.start_asset_analysis(session.id, asset.id)
            job = worker_batch.create_job(
                scope="query", stage="analyze", session_id=session.id, asset_id=asset.id
            )
            payload = worker_batch.job_payload(job.id)
            payload["attempt"] = 1
            worker_result = batch_processing._run_query_analysis(payload)
            stored_analysis = worker_batch.get_asset_analysis(session.id, asset.id)
            stored_evidence = stored_analysis.evidence if stored_analysis else {}
            runs, total = worker_batch.list_detection_runs(
                scope="query", asset_id=asset.id, session_id=session.id
            )
            prompt_kept = worker_session.get(session.id).original_prompt == "preserve this prompt"
            runner.check(
                "query worker persists run and keeps legacy analysis/prompt behavior",
                worker_result.get("status") == "ready"
                and stored_analysis is not None
                and stored_analysis.id == analysis.id
                and stored_analysis.status == "ready"
                and stored_evidence.get("status") == "ok"
                and all(key in stored_evidence for key in ("engine", "image", "preprocessing", "quality", "colors", "asset_role", "classification", "detections"))
                and (stored_evidence.get("detections") or {}).get("status") == "ok"
                and total == 1
                and runs[0].status == "ok"
                and runs[0].job_id == job.id
                and runs[0].job_attempt == 1
                and prompt_kept,
                f"total={total}",
            )

            # Query detection failure isolation (other CV stages continue)
            failed_session = worker_session.create()
            failed_asset = worker_session.add_asset(
                failed_session,
                role="mastershot",
                filename="ots.jpg",
                mime_type="image/jpeg",
                data=ots_bytes,
            )
            worker_batch.start_asset_analysis(failed_session.id, failed_asset.id)
            failed_job = worker_batch.create_job(
                scope="query",
                stage="analyze",
                session_id=failed_session.id,
                asset_id=failed_asset.id,
            )
            failed_payload = worker_batch.job_payload(failed_job.id)
            failed_payload["attempt"] = 1
            with patched(detector, detect=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("forced detector failure"))):
                failed_worker_result = batch_processing._run_query_analysis(failed_payload)
            failed_analysis = worker_batch.get_asset_analysis(failed_session.id, failed_asset.id)
            failed_evidence = failed_analysis.evidence if failed_analysis else {}
            failed_runs, failed_total = worker_batch.list_detection_runs(
                scope="query", asset_id=failed_asset.id, session_id=failed_session.id
            )
            runner.check(
                "query detection failure keeps other CV stages and persists failed run",
                failed_worker_result.get("status") == "ready"
                and failed_analysis is not None
                and failed_analysis.status == "ready"
                and (failed_evidence.get("detections") or {}).get("status") == "failed"
                and (failed_evidence.get("detections") or {}).get("error_code")
                == "detector_exception"
                and (failed_evidence.get("classification") or {}).get("status") == "ok"
                and (failed_evidence.get("quality") or {})
                and failed_total == 1
                and failed_runs[0].status == "failed"
                and failed_runs[0].error_code == "detector_exception"
                and "forced detector failure" in (failed_runs[0].error or "")
                and not worker_batch.list_detection_objects(failed_runs[0]),
            )

            # Query CV disabled is honest and does not create an ok run
            disabled_session = worker_session.create()
            disabled_asset = worker_session.add_asset(
                disabled_session,
                role="mastershot",
                filename="multi.jpg",
                mime_type="image/jpeg",
                data=fixture_bytes,
            )
            worker_batch.start_asset_analysis(disabled_session.id, disabled_asset.id)
            disabled_job = worker_batch.create_job(
                scope="query",
                stage="analyze",
                session_id=disabled_session.id,
                asset_id=disabled_asset.id,
            )
            disabled_payload = worker_batch.job_payload(disabled_job.id)
            disabled_payload["attempt"] = 1
            with patched(batch_processing, CV_ENABLED=False):
                disabled_result = batch_processing._run_query_analysis(disabled_payload)
            disabled_analysis = worker_batch.get_asset_analysis(
                disabled_session.id, disabled_asset.id
            )
            disabled_runs, disabled_total = worker_batch.list_detection_runs(
                scope="query",
                asset_id=disabled_asset.id,
                session_id=disabled_session.id,
            )
            runner.check(
                "query CV disabled records disabled detection run, never ok",
                disabled_result.get("status") == "failed"
                and disabled_analysis is not None
                and disabled_analysis.status == "failed"
                and disabled_total == 1
                and disabled_runs[0].status == "disabled"
                and disabled_runs[0].error_code == "cv_disabled",
            )

            # Batch processing, retry traceability and failure isolation
            batch_state = worker_batch.create()
            batch_id = batch_state.id
            asset = worker_batch.add_asset(
                batch_state,
                category="mastershot_images",
                kind="mastershot_image",
                original_filename="multi.jpg",
                ext=".jpg",
                mime_type="image/jpeg",
                data=fixture_bytes,
            )
            job = worker_batch.create_job(
                scope="batch", stage="ingest", batch_id=batch_id, asset_id=asset.id
            )
            batch_processing.execute_job(job.id)
            first_job = worker_batch.get_job(job.id)
            first_asset = worker_batch.asset_record(batch_id, asset.id)
            first_runs, first_total = worker_batch.list_detection_runs(
                scope="batch", asset_id=asset.id, batch_id=batch_id
            )
            first_legacy = worker_batch.evidence_for_asset(asset.id)
            runner.check(
                "batch worker persists per-image run and keeps job/legacy evidence",
                first_job is not None
                and first_job.status == "ready"
                and first_job.attempts == 1
                and first_asset is not None
                and first_asset.processing_status in {"ready", "needs_review"}
                and first_total == 1
                and first_runs[0].status == "ok"
                and first_runs[0].batch_id == batch_id
                and first_runs[0].job_id == job.id
                and first_runs[0].job_attempt == 1
                and bool(first_legacy),
                f"status={first_asset.processing_status if first_asset else None} total={first_total}",
            )
            worker_batch.queue_job_again(job.id)
            batch_processing.execute_job(job.id)
            retried_job = worker_batch.get_job(job.id)
            retried_runs, retried_total = worker_batch.list_detection_runs(
                scope="batch", asset_id=asset.id, batch_id=batch_id
            )
            batch_processing.execute_job(job.id)  # non-queued job: no accidental run
            after_noop_total = worker_batch.list_detection_runs(
                scope="batch", asset_id=asset.id, batch_id=batch_id
            )[1]
            old_kept = worker_batch.get_detection_run(
                first_runs[0].id, scope="batch", asset_id=asset.id, batch_id=batch_id
            )
            runner.check(
                "batch retry creates a traceable new run without duplicate attempts",
                retried_job is not None
                and retried_job.status == "ready"
                and retried_job.attempts == 2
                and retried_total == 2
                and after_noop_total == 2
                and retried_runs[0].job_id == job.id
                and retried_runs[0].job_attempt == 2
                and retried_runs[0].id != first_runs[0].id
                and old_kept is not None
                and retried_runs[0].status == "ok",
                f"attempts={retried_job.attempts if retried_job else None} total={retried_total}",
            )
            # Failed sibling asset must not corrupt the first asset.
            bad_asset = worker_batch.add_asset(
                worker_batch.get(batch_id),
                category="mastershot_images",
                kind="mastershot_image",
                original_filename="corrupt.jpg",
                ext=".jpg",
                mime_type="image/jpeg",
                data=b"not-a-valid-image-bytes",
            )
            bad_job = worker_batch.create_job(
                scope="batch", stage="ingest", batch_id=batch_id, asset_id=bad_asset.id
            )
            batch_processing.execute_job(bad_job.id)
            bad_job_done = worker_batch.get_job(bad_job.id)
            bad_asset_done = worker_batch.asset_record(batch_id, bad_asset.id)
            bad_runs, bad_total = worker_batch.list_detection_runs(
                scope="batch", asset_id=bad_asset.id, batch_id=batch_id
            )
            good_still = worker_batch.list_detection_runs(
                scope="batch", asset_id=asset.id, batch_id=batch_id
            )
            runner.check(
                "failed batch image records failed run without corrupting sibling",
                bad_job_done is not None
                and bad_asset_done is not None
                and bad_asset_done.processing_status == "failed"
                and bad_total == 1
                and bad_runs[0].status == "failed"
                and not worker_batch.list_detection_objects(bad_runs[0])
                and good_still[1] == 2
                and all(item.status == "ok" for item in good_still[0]),
            )
            # A third valid asset after the failed one still succeeds.
            later_asset = worker_batch.add_asset(
                worker_batch.get(batch_id),
                category="mastershot_images",
                kind="mastershot_image",
                original_filename="indoor.jpg",
                ext=".jpg",
                mime_type="image/jpeg",
                data=INDOOR_FIXTURE.read_bytes(),
            )
            later_job = worker_batch.create_job(
                scope="batch", stage="ingest", batch_id=batch_id, asset_id=later_asset.id
            )
            batch_processing.execute_job(later_job.id)
            later_runs, later_total = worker_batch.list_detection_runs(
                scope="batch", asset_id=later_asset.id, batch_id=batch_id
            )
            runner.check(
                "batch processing continues independently after a failed asset",
                later_total == 1
                and later_runs[0].status == "ok"
                and later_runs[0].batch_id == batch_id,
            )
            worker_batch.delete(batch_id)
            runner.check(
                "worker batch deletion clears detection history",
                worker_batch.list_detection_runs(
                    scope="batch", asset_id=asset.id, batch_id=batch_id
                )[1]
                == 0,
            )
            for item in (session, failed_session, disabled_session):
                worker_batch.delete_detection_runs(scope="query", session_id=item.id)
                worker_session.delete(item.id)
    finally:
        worker_batch.close()
        worker_session.close()


def _raises(exc_type, fn) -> bool:
    try:
        fn()
    except exc_type:
        return True
    except Exception:
        return False
    return False


def _raises_sqlalchemy(fn) -> bool:
    try:
        fn()
    except SQLAlchemyError:
        return True
    except Exception:
        return False
    return False


class HttpClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")

    def request(self, method: str, path: str, *, json_body=None, form=None, file=None):
        url = self.base_url + path
        headers = {}
        data = None
        if form is not None:
            boundary = f"----imgqa{uuid.uuid4().hex}"
            parts: list[bytes] = []
            for key, value in form.items():
                if value is None:
                    continue
                parts.append(
                    (
                        f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n"
                        f"{value}\r\n"
                    ).encode()
                )
            if file is not None:
                field, filename, content_type, content = file
                parts.append(
                    (
                        f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"; "
                        f"filename=\"{filename}\"\r\nContent-Type: {content_type}\r\n\r\n"
                    ).encode()
                    + content
                    + b"\r\n"
                )
            parts.append(f"--{boundary}--\r\n".encode())
            data = b"".join(parts)
            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        elif json_body is not None:
            data = json.dumps(json_body).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                raw = response.read()
                status = response.status
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            status = exc.code
        try:
            parsed = json.loads(raw.decode()) if raw else None
        except Exception:
            parsed = raw.decode(errors="replace")
        return status, parsed


def wait_for(fn, predicate, *, timeout: float = 45.0, interval: float = 0.3):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = fn()
        if predicate(last):
            return last, True
        time.sleep(interval)
    return last, False


def db_scalar(sql: str, params: dict) -> int:
    engine = database.get_engine(DATABASE_URL)
    with engine.connect() as connection:
        return int(connection.execute(text(sql), params).scalar() or 0)


def validate_http_evidence(
    runner: Runner,
    label: str,
    data: dict,
    *,
    scope: str,
    session_id: str | None,
    batch_id: str | None,
    asset_id: str,
    expected_person_min: int = 0,
) -> None:
    run = data.get("run") or {}
    detections = data.get("detections") or []
    filtered = data.get("filtered_detections") or []
    counts = run.get("counts") or {}
    accounting = run.get("accounting") or {}
    provenance = run.get("model_provenance") or {}
    runner.check(
        f"{label}: API run response preserves versioned contract and parent",
        data.get("schema_version") == DETECTION_EVIDENCE_SCHEMA_VERSION
        and data.get("scope") == scope
        and data.get("session_id") == session_id
        and data.get("batch_id") == batch_id
        and data.get("asset_id") == asset_id
        and data.get("selected_run_id") == run.get("id")
        and run.get("schema_version") == DETECTION_EVIDENCE_SCHEMA_VERSION
        and run.get("scope") == scope
        and run.get("session_id") == session_id
        and run.get("batch_id") == batch_id
        and run.get("asset_id") == asset_id
        and run.get("status") == "ok"
        and run.get("model") == CV_DETECTION_MODEL_ID
        and run.get("model_id") == CV_DETECTION_MODEL_ID
        and run.get("model_version") == CV_DETECTION_MODEL_VERSION
        and run.get("pipeline_version") == CV_PIPELINE_VERSION
        and provenance.get("sha256") == CV_DETECTION_SHA256
        and bool(run.get("thresholds"))
        and bool(run.get("preprocessing"))
        and bool(run.get("readiness")),
        f"run={run.get('id')} status={run.get('status')}",
    )
    runner.check(
        f"{label}: API counts/accounting and accepted/filtered separation match",
        len(detections) == counts.get("total")
        and len(filtered) == counts.get("filtered")
        and counts.get("person", 0) >= expected_person_min
        and accounting.get("application_accepted") == len(detections)
        and accounting.get("application_filtered") == len(filtered)
        and accounting.get("nms_output") == (accounting.get("nms_output") or 0)
        and counts.get("candidates") == accounting.get("application_evaluated"),
        f"accepted={len(detections)} filtered={len(filtered)} person={counts.get('person')}",
    )
    runner.check(
        f"{label}: accepted API objects carry traceable fields and detector order",
        all(
            item.get("decision") == "accepted"
            and item.get("class") == item.get("class_name")
            and isinstance(item.get("class_id"), int)
            and isinstance(item.get("category_group"), str)
            and isinstance(item.get("confidence"), (int, float))
            and isinstance(item.get("bbox"), dict)
            and isinstance(item.get("bbox_pixels"), dict)
            and isinstance(item.get("bbox_normalized"), dict)
            and isinstance(item.get("bbox_source_pixels"), list)
            and len(item.get("bbox_source_pixels") or []) == 4
            and isinstance(item.get("centroid_source_pixels"), list)
            and len(item.get("centroid_source_pixels") or []) == 2
            and isinstance(item.get("centroid_normalized"), dict)
            and isinstance(item.get("area_ratio"), (int, float))
            and item.get("image_width")
            and item.get("image_height")
            and item.get("status") == "ok"
            and item.get("asset_id") == asset_id
            and item.get("session_id") == session_id
            and item.get("batch_id") == batch_id
            and item.get("run_id") == run.get("id")
            and item.get("model_id") == CV_DETECTION_MODEL_ID
            and item.get("schema_version") == DETECTION_EVIDENCE_SCHEMA_VERSION
            and bool(item.get("preprocessing"))
            and bool(item.get("model_provenance"))
            and bool(item.get("readiness"))
            and bool(item.get("created_at"))
            for item in detections
        ),
    )
    ids = [item.get("detection_id") for item in detections] + [
        item.get("detection_id") for item in filtered
    ]
    runner.check(
        f"{label}: accepted/filtered detection IDs are unique and honest",
        len(ids) == len(set(ids))
        and all(item.get("decision") == "filtered" and item.get("filter_reasons") for item in filtered),
    )


def http_checks(runner: Runner, base_url: str, have_postgres: bool) -> None:
    client = HttpClient(base_url)
    created_sessions: list[str] = []
    created_batches: list[str] = []
    try:
        status, health = client.request("GET", "/api/health")
        cv = (health or {}).get("computer_vision") or {}
        runner.check(
            "HTTP health keeps legacy CV modules and reports ok",
            status == 200
            and (health or {}).get("database_ok") is True
            and LEGACY_MODULES <= set((cv.get("modules") or {}).keys())
            and cv.get("pipeline_version") == CV_PIPELINE_VERSION,
            f"status={status} modules={sorted((cv.get('modules') or {}).keys())}",
        )

        # ---------------- Query lifecycle
        status, session = client.request("POST", "/api/sessions")
        session_id = (session or {}).get("session_id")
        created_sessions.append(session_id)
        status, patched_session = client.request(
            "PATCH", f"/api/sessions/{session_id}", json_body={"original_prompt": "keep prompt"}
        )
        runner.check(
            "HTTP query session creation and prompt patch remain compatible",
            status == 200 and (patched_session or {}).get("original_prompt") == "keep prompt",
        )
        status, asset = client.request(
            "POST",
            f"/api/sessions/{session_id}/images",
            form={"role": "mastershot"},
            file=("file", "multi.jpg", "image/jpeg", MULTI_FIXTURE.read_bytes()),
        )
        asset_id = (asset or {}).get("id")
        runner.check("HTTP query image upload accepted", status == 201 and bool(asset_id))
        (analysis_status, analysis_data), ok = wait_for(
            lambda: client.request("GET", f"/api/sessions/{session_id}/images/{asset_id}/analysis"),
            lambda res: res[0] == 200
            and (res[1] or {}).get("status") in {"ready", "failed"},
            timeout=45,
        )
        evidence = (analysis_data or {}).get("evidence") or {}
        runner.check(
            "HTTP query analysis stays ready with legacy M2/M3.2 evidence",
            ok
            and analysis_status == 200
            and (analysis_data or {}).get("status") == "ready"
            and all(
                key in evidence
                for key in (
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
                )
            )
            and (evidence.get("detections") or {}).get("status") == "ok",
        )
        (det_status, det_data), ok = wait_for(
            lambda: client.request("GET", f"/api/sessions/{session_id}/images/{asset_id}/detections"),
            lambda res: res[0] == 200 and (res[1] or {}).get("run", {}).get("status") == "ok",
            timeout=30,
        )
        runner.check(
            "HTTP query detection endpoint returns persisted latest run",
            ok and det_status == 200,
            f"status={det_status}",
        )
        validate_http_evidence(
            runner,
            "HTTP query",
            det_data or {},
            scope="query",
            session_id=session_id,
            batch_id=None,
            asset_id=asset_id,
            expected_person_min=2,
        )
        status, alias = client.request(
            "GET", f"/api/sessions/{session_id}/assets/{asset_id}/detections"
        )
        runner.check(
            "HTTP query /assets alias returns identical evidence",
            status == 200 and (alias or {}).get("selected_run_id") == det_data.get("selected_run_id"),
        )
        status, legacy_list = client.request("GET", f"/api/sessions/{session_id}/analyses")
        runner.check(
            "HTTP query analyses list still exposes legacy evidence",
            status == 200
            and any(
                item.get("asset_id") == asset_id
                and ((item.get("evidence") or {}).get("detections") or {}).get("status") == "ok"
                for item in (legacy_list or {}).get("items", [])
            ),
        )
        first_run_id = det_data.get("run", {}).get("id")
        first_counts = det_data.get("run", {}).get("counts")
        first_detections = det_data.get("detections")
        status, runs_list = client.request(
            "GET", f"/api/sessions/{session_id}/images/{asset_id}/detection-runs"
        )
        runner.check(
            "HTTP query detection-runs lists latest with metadata",
            status == 200
            and (runs_list or {}).get("total") == 1
            and (runs_list or {}).get("latest_run_id") == first_run_id
            and len((runs_list or {}).get("items", [])) == 1
            and (runs_list["items"][0] or {}).get("is_latest") is True
            and (runs_list["items"][0] or {}).get("counts") == first_counts,
        )
        status, run_detail = client.request(
            "GET",
            f"/api/sessions/{session_id}/images/{asset_id}/detection-runs/{first_run_id}",
        )
        runner.check(
            "HTTP query single-run lookup returns historical evidence",
            status == 200 and (run_detail or {}).get("selected_run_id") == first_run_id,
        )
        status, by_run = client.request(
            "GET",
            f"/api/sessions/{session_id}/images/{asset_id}/detections?run_id={first_run_id}",
        )
        runner.check(
            "HTTP query detections run_id selector works",
            status == 200 and (by_run or {}).get("selected_run_id") == first_run_id,
        )

        # Re-analysis creates a new immutable run; history stays retrievable.
        status, queued = client.request(
            "POST", f"/api/sessions/{session_id}/images/{asset_id}/analyze"
        )
        (_, runs_after), runs_ok = wait_for(
            lambda: client.request(
                "GET", f"/api/sessions/{session_id}/images/{asset_id}/detection-runs"
            ),
            lambda res: res[0] == 200
            and (res[1] or {}).get("total") == 2
            and (res[1] or {}).get("latest_run_id") != first_run_id,
            timeout=45,
        )
        second_run_id = (runs_after or {}).get("latest_run_id")
        status_new_det, new_det = client.request(
            "GET", f"/api/sessions/{session_id}/images/{asset_id}/detections"
        )
        runner.check(
            "HTTP query re-analysis creates an ok second run",
            status == 202
            and runs_ok
            and status_new_det == 200
            and (new_det or {}).get("selected_run_id") == second_run_id
            and (new_det or {}).get("run", {}).get("status") == "ok",
        )
        runner.check(
            "HTTP query history keeps newest-first runs and old run intact",
            runs_ok
            and [item.get("id") for item in (runs_after or {}).get("items", [])]
            == [second_run_id, first_run_id]
            and (runs_after.get("items", [])[0] or {}).get("is_latest") is True
            and (runs_after.get("items", [])[1] or {}).get("is_latest") is False
            and (runs_after.get("items", [])[0] or {}).get("job_id")
            != (runs_after.get("items", [])[1] or {}).get("job_id"),
        )
        status, old_detail = client.request(
            "GET",
            f"/api/sessions/{session_id}/images/{asset_id}/detection-runs/{first_run_id}",
        )
        runner.check(
            "HTTP query historical run retains its original objects",
            status == 200
            and (old_detail or {}).get("selected_run_id") == first_run_id
            and (old_detail or {}).get("run", {}).get("id") == first_run_id
            and (old_detail or {}).get("detections") == first_detections
            and (old_detail or {}).get("latest_run_id") == second_run_id,
        )

        # Empty results (blank image) are a valid ok run, not an error.
        _, blank_session = client.request("POST", "/api/sessions")
        blank_session_id = blank_session["session_id"]
        created_sessions.append(blank_session_id)
        status, blank_asset = client.request(
            "POST",
            f"/api/sessions/{blank_session_id}/images",
            form={"role": "mastershot"},
            file=("file", "blank.jpg", "image/jpeg", jpeg_blank()),
        )
        blank_asset_id = (blank_asset or {}).get("id")
        (_, blank_det), blank_ok = wait_for(
            lambda: client.request(
                "GET",
                f"/api/sessions/{blank_session_id}/images/{blank_asset_id}/detections",
            ),
            lambda res: res[0] == 200
            and (res[1] or {}).get("run", {}).get("status") == "ok",
            timeout=45,
        )
        runner.check(
            "HTTP empty detections return 200 with honest zero counts",
            status == 201
            and blank_ok
            and (blank_det or {}).get("detections") == []
            and (blank_det or {}).get("run", {}).get("counts", {}).get("total") == 0
            and (blank_det or {}).get("run", {}).get("status") == "ok",
        )

        # Missing/ownership/association errors and cleanup semantics.
        status, missing_asset = client.request(
            "GET", f"/api/sessions/{session_id}/images/doesnotexist/detections"
        )
        runner.check(
            "HTTP query missing asset is rejected",
            status == 404 and missing_asset.get("detail") == "Image not found in this session.",
            str(missing_asset),
        )
        status, missing_run = client.request(
            "GET",
            f"/api/sessions/{session_id}/images/{asset_id}/detection-runs/doesnotexist",
        )
        runner.check(
            "HTTP query missing run is rejected",
            status == 404
            and missing_run.get("detail") == "Detection run not found for this image.",
            str(missing_run),
        )
        status, cross_session = client.request(
            "GET", f"/api/sessions/{blank_session_id}/images/{asset_id}/detections"
        )
        runner.check(
            "HTTP query cross-session asset is rejected",
            status == 404
            and cross_session.get("detail") == "Image not found in this session.",
        )
        status, cross_run = client.request(
            "GET",
            f"/api/sessions/{blank_session_id}/images/{blank_asset_id}/detections?run_id={first_run_id}",
        )
        runner.check(
            "HTTP query cross-session run ID is rejected",
            status == 404
            and cross_run.get("detail") == "Detection run not found for this image.",
        )
        status, missing_session = client.request(
            "GET", "/api/sessions/doesnotexist/images/x/detections"
        )
        runner.check(
            "HTTP query missing session is rejected",
            status == 404 and missing_session.get("detail") == "Session not found or expired.",
        )

        status, _ = client.request(
            "DELETE", f"/api/sessions/{blank_session_id}/analyses/{blank_asset_id}"
        )
        status_runs, blank_runs = client.request(
            "GET",
            f"/api/sessions/{blank_session_id}/images/{blank_asset_id}/detection-runs",
        )
        status_det, blank_after = client.request(
            "GET", f"/api/sessions/{blank_session_id}/images/{blank_asset_id}/detections"
        )
        runner.check(
            "HTTP deleting analysis clears detection history for the asset",
            status == 204
            and status_runs == 200
            and (blank_runs or {}).get("total") == 0
            and status_det == 404
            and blank_after.get("detail") == "No detection evidence for this image yet.",
        )
        # Re-run blank once more, then delete image and verify cleanup.
        client.request(
            "POST", f"/api/sessions/{blank_session_id}/images/{blank_asset_id}/analyze"
        )
        (_, blank_again), blank_again_ok = wait_for(
            lambda: client.request(
                "GET",
                f"/api/sessions/{blank_session_id}/images/{blank_asset_id}/detections",
            ),
            lambda res: res[0] == 200,
            timeout=30,
        )
        blank_run_ids = [((blank_again or {}).get("run") or {}).get("id")]
        delete_status, _ = client.request(
            "DELETE", f"/api/sessions/{blank_session_id}/images/{blank_asset_id}"
        )
        gone_status, _ = client.request(
            "GET",
            f"/api/sessions/{blank_session_id}/images/{blank_asset_id}/detection-runs",
        )
        if have_postgres:
            run_left = db_scalar(
                "SELECT count(*) FROM detection_runs WHERE asset_id = :asset",
                {"asset": blank_asset_id},
            )
            obj_left = db_scalar(
                "SELECT count(*) FROM detection_objects WHERE asset_id = :asset",
                {"asset": blank_asset_id},
            )
        else:
            run_left = obj_left = 0
        runner.check(
            "HTTP deleting image clears persisted runs/objects and keeps session",
            blank_again_ok
            and delete_status == 204
            and gone_status == 404
            and (not have_postgres or (run_left == 0 and obj_left == 0)),
        )

        # ---------------- Batch lifecycle
        status, batch = client.request("POST", "/api/batches")
        batch_id = (batch or {}).get("batch_id")
        created_batches.append(batch_id)
        status, batch_asset_a = client.request(
            "POST",
            f"/api/batches/{batch_id}/assets",
            form={
                "category": "mastershot_images",
                "kind": "mastershot_image",
                "active": "true",
            },
            file=("file", "multi.jpg", "image/jpeg", MULTI_FIXTURE.read_bytes()),
        )
        batch_asset_a_id = (batch_asset_a or {}).get("id")
        status2, batch_asset_b = client.request(
            "POST",
            f"/api/batches/{batch_id}/assets",
            form={
                "category": "mastershot_images",
                "kind": "mastershot_image",
                "active": "true",
            },
            file=("file", "indoor.jpg", "image/jpeg", INDOOR_FIXTURE.read_bytes()),
        )
        batch_asset_b_id = (batch_asset_b or {}).get("id")
        status_doc, doc_asset = client.request(
            "POST",
            f"/api/batches/{batch_id}/assets",
            form={
                "category": "descriptions",
                "kind": "character_description",
                "active": "true",
            },
            file=("file", "char.txt", "text/plain", b"MAYA\nA determined detective."),
        )
        doc_asset_id = (doc_asset or {}).get("id")
        runner.check(
            "HTTP batch creation and multi-kind upload accepted",
            status == 201
            and status2 == 201
            and status_doc == 201
            and all((batch_asset_a_id, batch_asset_b_id, doc_asset_id)),
        )
        (_, batch_a_det), batch_a_ok = wait_for(
            lambda: client.request(
                "GET",
                f"/api/batches/{batch_id}/assets/{batch_asset_a_id}/detections",
            ),
            lambda res: res[0] == 200 and (res[1] or {}).get("run", {}).get("status") == "ok",
            timeout=45,
        )
        (_, batch_b_det), batch_b_ok = wait_for(
            lambda: client.request(
                "GET",
                f"/api/batches/{batch_id}/assets/{batch_asset_b_id}/detections",
            ),
            lambda res: res[0] == 200 and (res[1] or {}).get("run", {}).get("status") == "ok",
            timeout=45,
        )
        runner.check(
            "HTTP batch assets persist independent per-image runs",
            batch_a_ok
            and batch_b_ok
            and batch_a_det["run"]["id"] != batch_b_det["run"]["id"]
            and batch_a_det["run"]["asset_id"] == batch_asset_a_id
            and batch_b_det["run"]["asset_id"] == batch_asset_b_id
            and batch_a_det["run"]["batch_id"] == batch_id
            and batch_b_det["run"]["batch_id"] == batch_id,
        )
        validate_http_evidence(
            runner,
            "HTTP batch",
            batch_a_det or {},
            scope="batch",
            session_id=None,
            batch_id=batch_id,
            asset_id=batch_asset_a_id,
            expected_person_min=2,
        )
        status, batch_detail = client.request("GET", f"/api/batches/{batch_id}")
        detail_assets = {item["id"]: item for item in (batch_detail or {}).get("assets", [])}
        meta_a = (detail_assets.get(batch_asset_a_id) or {}).get("document_meta") or {}
        runner.check(
            "HTTP batch detail keeps legacy asset processing and extracted metadata",
            status == 200
            and (detail_assets.get(batch_asset_a_id) or {}).get("processing_status")
            in {"ready", "needs_review"}
            and meta_a.get("people", 0) >= 2
            and meta_a.get("objects", 0) >= 1,
            f"meta={meta_a}",
        )
        status, doc_det = client.request(
            "GET", f"/api/batches/{batch_id}/assets/{doc_asset_id}/detections"
        )
        status_doc_runs, doc_runs = client.request(
            "GET", f"/api/batches/{batch_id}/assets/{doc_asset_id}/detection-runs"
        )
        runner.check(
            "HTTP batch non-image asset exposes honest empty history",
            status == 404
            and doc_det.get("detail") == "No detection evidence for this asset yet."
            and status_doc_runs == 200
            and (doc_runs or {}).get("total") == 0
            and (doc_runs or {}).get("items") == [],
        )
        first_batch_run_id = batch_a_det["run"]["id"]
        status, batch_runs = client.request(
            "GET", f"/api/batches/{batch_id}/assets/{batch_asset_a_id}/detection-runs"
        )
        runner.check(
            "HTTP batch detection-runs list reports latest metadata",
            status == 200
            and (batch_runs or {}).get("total") == 1
            and (batch_runs or {}).get("latest_run_id") == first_batch_run_id
            and (batch_runs["items"][0] or {}).get("batch_id") == batch_id,
        )
        status, batch_run_detail = client.request(
            "GET",
            f"/api/batches/{batch_id}/assets/{batch_asset_a_id}/detection-runs/{first_batch_run_id}",
        )
        runner.check(
            "HTTP batch single run endpoint works",
            status == 200
            and (batch_run_detail or {}).get("selected_run_id") == first_batch_run_id,
        )

        # Retry the existing batch job: new attempt => new run, no duplicates.
        status, jobs = client.request("GET", f"/api/batches/{batch_id}/processing")
        batch_job = next(
            (
                item
                for item in (jobs or [])
                if item.get("asset_id") == batch_asset_a_id
            ),
            None,
        )
        retry_status, retried = client.request(
            "POST",
            f"/api/batches/{batch_id}/processing/{batch_job['id']}/retry",
        ) if batch_job else (0, None)
        (_, retried_runs), retried_ok = wait_for(
            lambda: client.request(
                "GET",
                f"/api/batches/{batch_id}/assets/{batch_asset_a_id}/detection-runs",
            ),
            lambda res: res[0] == 200
            and (res[1] or {}).get("total") == 2
            and (res[1] or {}).get("latest_run_id") != first_batch_run_id,
            timeout=45,
        )
        (_, retried_job), job_ok = wait_for(
            lambda: client.request(
                "GET", f"/api/batches/{batch_id}/processing/{batch_job['id']}"
            )
            if batch_job
            else (0, None),
            lambda res: res[0] == 200 and (res[1] or {}).get("status") == "ready",
            timeout=15,
        )
        runner.check(
            "HTTP batch retry creates new attempt run without accidental duplicates",
            retry_status == 200
            and retried_ok
            and job_ok
            and (retried_job or {}).get("attempts") == 2
            and (retried_runs or {}).get("total") == 2
            and retried_runs["items"][0].get("job_id") == batch_job["id"]
            and retried_runs["items"][0].get("job_attempt") == 2
            and retried_runs["items"][0].get("id") != first_batch_run_id
            and retried_runs["items"][1].get("job_attempt") == 1,
            f"total={(retried_runs or {}).get('total')} attempts={(retried_job or {}).get('attempts')}",
        )
        status, old_batch_run = client.request(
            "GET",
            f"/api/batches/{batch_id}/assets/{batch_asset_a_id}/detection-runs/{first_batch_run_id}",
        )
        runner.check(
            "HTTP batch old run remains retrievable after retry",
            status == 200
            and (old_batch_run or {}).get("selected_run_id") == first_batch_run_id
            and (old_batch_run or {}).get("run", {}).get("job_attempt") == 1,
        )
        second_batch_run_id = retried_runs["latest_run_id"]
        batch_b_run_id = batch_b_det["run"]["id"]

        # Ownership and association errors across query/batch.
        status, other_batch = client.request("POST", "/api/batches")
        other_batch_id = (other_batch or {}).get("batch_id")
        created_batches.append(other_batch_id)
        status_cross_asset, cross_asset_resp = client.request(
            "GET", f"/api/batches/{other_batch_id}/assets/{batch_asset_a_id}/detections"
        )
        status_cross_run, cross_run_resp = client.request(
            "GET",
            f"/api/batches/{batch_id}/assets/{batch_asset_a_id}/detections?run_id={batch_b_run_id}",
        )
        status_doc_run, doc_run_resp = client.request(
            "GET",
            f"/api/batches/{batch_id}/assets/{doc_asset_id}/detections?run_id={first_batch_run_id}",
        )
        status_query_cross, query_cross_resp = client.request(
            "GET", f"/api/sessions/{session_id}/images/{batch_asset_a_id}/detections"
        )
        status_batch_cross, batch_cross_resp = client.request(
            "GET", f"/api/batches/{batch_id}/assets/{asset_id}/detections"
        )
        status_missing_batch, missing_batch_resp = client.request(
            "GET", "/api/batches/doesnotexist/assets/x/detections"
        )
        status_missing_asset, missing_asset_resp = client.request(
            "GET", f"/api/batches/{batch_id}/assets/doesnotexist/detections"
        )
        runner.check(
            "HTTP batch/query association and missing-target errors are consistent",
            status_cross_asset == 404
            and cross_asset_resp.get("detail") == "Asset not found in this batch."
            and status_cross_run == 404
            and cross_run_resp.get("detail") == "Detection run not found for this asset."
            and status_doc_run == 404
            and doc_run_resp.get("detail") == "Detection run not found for this asset."
            and status_query_cross == 404
            and query_cross_resp.get("detail") == "Image not found in this session."
            and status_batch_cross == 404
            and batch_cross_resp.get("detail") == "Asset not found in this batch."
            and status_missing_batch == 404
            and missing_batch_resp.get("detail") == "Batch not found."
            and status_missing_asset == 404
            and missing_asset_resp.get("detail") == "Asset not found in this batch.",
            f"{status_cross_asset}/{status_cross_run}/{status_doc_run}/{status_query_cross}/{status_batch_cross}/{status_missing_batch}/{status_missing_asset}",
        )

        # Remove asset B: clears its history, leaves asset A and batch intact.
        status, _ = client.request("DELETE", f"/api/batches/{batch_id}/assets/{batch_asset_b_id}")
        status_gone, _ = client.request(
            "GET", f"/api/batches/{batch_id}/assets/{batch_asset_b_id}/detections"
        )
        status_a_kept, a_kept = client.request(
            "GET", f"/api/batches/{batch_id}/assets/{batch_asset_a_id}/detection-runs"
        )
        if have_postgres:
            b_runs_left = db_scalar(
                "SELECT count(*) FROM detection_runs WHERE asset_id = :asset",
                {"asset": batch_asset_b_id},
            )
            b_objects_left = db_scalar(
                "SELECT count(*) FROM detection_objects WHERE asset_id = :asset",
                {"asset": batch_asset_b_id},
            )
        else:
            b_runs_left = b_objects_left = 0
        runner.check(
            "HTTP batch asset removal clears only its runs/objects",
            status == 204
            and status_gone == 404
            and status_a_kept == 200
            and (a_kept or {}).get("total") == 2
            and (not have_postgres or (b_runs_left == 0 and b_objects_left == 0)),
        )

        # Cleanup sessions/batches and verify DB rows are gone when accessible.
        status, _ = client.request("DELETE", f"/api/sessions/{session_id}")
        status_gone_session, _ = client.request("GET", f"/api/sessions/{session_id}")
        created_sessions.remove(session_id)
        status_batch, _ = client.request("DELETE", f"/api/batches/{batch_id}")
        status_gone_batch, _ = client.request("GET", f"/api/batches/{batch_id}")
        created_batches.remove(batch_id)
        created_batches.remove(other_batch_id)
        client.request("DELETE", f"/api/sessions/{blank_session_id}")
        created_sessions.remove(blank_session_id)
        client.request("DELETE", f"/api/batches/{other_batch_id}")
        if have_postgres:
            session_runs_left = db_scalar(
                "SELECT count(*) FROM detection_runs WHERE session_id = :sid",
                {"sid": session_id},
            )
            session_objects_left = db_scalar(
                "SELECT count(*) FROM detection_objects WHERE asset_id = :asset",
                {"asset": asset_id},
            )
            batch_runs_left = db_scalar(
                "SELECT count(*) FROM detection_runs WHERE batch_id = :bid",
                {"bid": batch_id},
            )
            batch_objects_left = db_scalar(
                "SELECT count(*) FROM detection_objects WHERE asset_id IN (:a, :b)",
                {"a": batch_asset_a_id, "b": doc_asset_id},
            )
        else:
            session_runs_left = session_objects_left = batch_runs_left = batch_objects_left = 0
        runner.check(
            "HTTP session/batch deletion clears persisted detection history",
            status == 204
            and status_gone_session == 404
            and status_batch == 204
            and status_gone_batch == 404
            and (
                not have_postgres
                or (
                    session_runs_left == 0
                    and session_objects_left == 0
                    and batch_runs_left == 0
                    and batch_objects_left == 0
                )
            ),
            f"session_left={session_runs_left}/{session_objects_left} batch_left={batch_runs_left}/{batch_objects_left}",
        )
    finally:
        for batch_id in created_batches:
            if batch_id:
                try:
                    client.request("DELETE", f"/api/batches/{batch_id}")
                except Exception:
                    pass
        for session_id in created_sessions:
            if session_id:
                try:
                    client.request("DELETE", f"/api/sessions/{session_id}")
                except Exception:
                    pass


def postgres_checks(runner: Runner, root: Path, live_result: dict | None) -> None:
    if not DATABASE_URL.startswith("postgres"):
        runner.skip(
            "PostgreSQL migration/store checks",
            "DATABASE_URL is not configured for PostgreSQL",
        )
        return
    runner.check(
        "PostgreSQL DATABASE_URL configured",
        DATABASE_URL.startswith("postgresql"),
    )
    check_schema(runner, "PostgreSQL", DATABASE_URL)
    pg_root = root / "postgres"
    batch_store = BatchStore(pg_root / "batches")
    session_store = SessionStore(pg_root / "sessions")
    try:
        check_store_core(
            runner, "PostgreSQL", batch_store, session_store, live_result, DATABASE_URL
        )
    finally:
        batch_store.close()
        session_store.close()
    # Reconnection after disposing pooled connections.
    fresh_batch = BatchStore(pg_root / "batches-reconnect")
    fresh_session = SessionStore(pg_root / "sessions-reconnect")
    try:
        session = fresh_session.create()
        asset = fresh_session.add_asset(
            session,
            role="mastershot",
            filename="multi.jpg",
            mime_type="image/jpeg",
            data=MULTI_FIXTURE.read_bytes(),
        )
        payload = (live_result or {}).get("detections") or detector.empty_result(status="ok")
        prepared = detection_evidence.prepare_detection_run(
            live_result if live_result is not None else {"status": "ok", "detections": payload},
            scope="query",
            asset_id=asset.id,
            session_id=session.id,
            job_id="jobreconnect",
            job_attempt=1,
        )
        run = fresh_batch.save_detection_run(prepared)
        fresh_batch.close()
        fresh_session.close()
        reconnect_batch = BatchStore(pg_root / "batches-reconnect-2")
        reconnect_session = SessionStore(pg_root / "sessions-reconnect-2")
        try:
            stored = reconnect_batch.get_detection_run(
                run.id, scope="query", asset_id=asset.id, session_id=session.id
            )
            objects = reconnect_batch.list_detection_objects(stored) if stored else []
            runner.check(
                "PostgreSQL run/objects survive connection pool dispose/reconnect",
                stored is not None
                and stored.id == run.id
                and len(objects) == len(prepared["objects"]),
            )
            reconnect_batch.delete_detection_runs(scope="query", session_id=session.id)
            reconnect_session.delete(session.id)
        finally:
            reconnect_batch.close()
            reconnect_session.close()
    finally:
        try:
            session_store.close() if hasattr(session_store, "close") else None
        except Exception:
            pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--postgres",
        action="store_true",
        help="Also validate PostgreSQL migration/store behavior using DATABASE_URL.",
    )
    parser.add_argument(
        "--base-url",
        default="",
        help="Also validate live Query/Batch APIs over HTTP.",
    )
    parser.add_argument(
        "--skip-sqlite",
        action="store_true",
        help="Skip the isolated temporary SQLite checks (used with --postgres/--base-url).",
    )
    args = parser.parse_args()

    runner = Runner()
    root = Path(tempfile.mkdtemp(prefix="imgqa-detection-persistence-"))
    try:
        live_result = check_query_result(runner)
        if not args.skip_sqlite:
            sqlite_db = root / "isolated" / "imgqa.db"
            sqlite_db.parent.mkdir(parents=True, exist_ok=True)
            sqlite_url = database.sqlite_url(sqlite_db)
            sqlite_batch = BatchStore(root / "isolated" / "batches", db_path=sqlite_db)
            sqlite_session = SessionStore(root / "isolated" / "sessions", db_path=sqlite_db)
            try:
                check_schema(runner, "SQLite isolated", sqlite_url)
                check_store_core(
                    runner,
                    "SQLite isolated",
                    sqlite_batch,
                    sqlite_session,
                    live_result,
                    sqlite_url,
                )
            finally:
                sqlite_batch.close()
                sqlite_session.close()
            check_worker_flows(runner, sqlite_url, root / "isolated", live_result)
        if args.postgres:
            postgres_checks(runner, root, live_result)
        if args.base_url:
            http_checks(runner, args.base_url, DATABASE_URL.startswith("postgres"))
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return runner.summary()


if __name__ == "__main__":
    sys.exit(main())
