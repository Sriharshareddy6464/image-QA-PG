import json
import time
from pathlib import Path

from app.config import CV_ENABLED
from app.services import detection_evidence
from app.services import document_intelligence as docs
from app.services import stores
from app.services.batches import BatchAsset
from app.services.cv import engine as cv_engine
from app.services.documents import extract_document

IMAGE_KINDS = {"character_reference", "environment_reference", "mastershot_image"}
SCRIPT_KINDS = {"screenplay_script", "structured_script"}
DESCRIPTION_KINDS = {"character_description", "environment_description", "supporting_knowledge"}
SHOT_KINDS = {"mastershot_excel", "production_shots_excel"}
DOCUMENT_KINDS = SCRIPT_KINDS | DESCRIPTION_KINDS | SHOT_KINDS


def _ext(asset: BatchAsset) -> str:
    return Path(asset.original_filename).suffix.lower()


def _read(store, asset: BatchAsset) -> bytes:
    return store.asset_path(asset).read_bytes()


def execute_job(job_id: str) -> None:
    store = stores.batch_store
    payload = store.job_payload(job_id)
    if payload is None or payload.get("status") not in {"queued"}:
        return
    store.mark_job_running(job_id)
    current_job = store.get_job(job_id)
    payload["attempt"] = current_job.attempts if current_job is not None else 1
    started = time.perf_counter()
    try:
        if payload["scope"] == "query":
            result = _run_query_analysis(payload)
        else:
            result = _run_batch_asset(payload)
        store.finish_job(
            job_id,
            status="ready",
            result=result,
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
        if payload.get("batch_id"):
            _refresh_batch_status(payload["batch_id"])
    except Exception as exc:
        store.finish_job(
            job_id,
            status="failed",
            error=f"{exc.__class__.__name__}: {str(exc)[:400]}",
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
        if payload.get("scope") == "query" and payload.get("session_id") and payload.get("asset_id"):
            analysis = store.get_asset_analysis(payload["session_id"], payload["asset_id"])
            if analysis is not None:
                store.finish_asset_analysis(
                    analysis.id,
                    status="failed",
                    error=f"{exc.__class__.__name__}: {str(exc)[:400]}",
                )
        if payload.get("batch_id"):
            _refresh_batch_status(payload["batch_id"])


# ------------------------------------------------------------------- query


def _run_query_analysis(payload: dict) -> dict:
    store = stores.batch_store
    session_id = payload["session_id"]
    asset_id = payload["asset_id"]
    analysis = store.get_asset_analysis(session_id, asset_id)
    if analysis is None:
        raise ValueError("Analysis record is missing.")

    state = stores.session_store.get(session_id)
    if state is None:
        raise ValueError("Session is missing.")
    asset = stores.session_store.asset(state, asset_id)
    if asset is None:
        raise ValueError("Image asset is missing.")
    data = stores.session_store.read_asset(state, asset)

    result = _analyze(
        data,
        context={
            "source": "query",
            "category": asset.role,
            "mime_type": getattr(asset, "mime_type", None),
        },
    )
    _persist_detection_evidence(
        result,
        scope="query",
        session_id=session_id,
        batch_id=None,
        asset_id=asset_id,
        job_id=payload.get("id"),
        job_attempt=payload.get("attempt"),
    )
    store.clear_evidence(asset_id=asset_id)
    _persist_evidence(result, batch_id=None, scope="query", asset_id=asset_id)
    status = "ready" if result.get("status") == "ok" else "failed"
    store.finish_asset_analysis(
        analysis.id,
        status=status,
        evidence=result,
        error=result.get("error") if status != "ready" else None,
    )
    return {
        "status": status,
        "modules": result.get("engine", {}).get("modules", {}),
        "duration_ms": result.get("duration_ms"),
    }


def _analyze(data: bytes, context: dict | None = None) -> dict:
    if not CV_ENABLED:
        return {
            "status": "failed",
            "error": "Local computer vision is disabled (CV_ENABLED=false).",
            "engine": {"modules": {}},
        }
    return cv_engine.analyze_image(data, context=context)


def _persist_detection_evidence(
    result: dict,
    *,
    scope: str,
    asset_id: str,
    session_id: str | None = None,
    batch_id: str | None = None,
    job_id: str | None = None,
    job_attempt: int | None = None,
):
    prepared = detection_evidence.prepare_detection_run(
        result,
        scope=scope,
        asset_id=asset_id,
        session_id=session_id,
        batch_id=batch_id,
        job_id=job_id,
        job_attempt=job_attempt,
        cv_enabled=CV_ENABLED,
    )
    return stores.batch_store.save_detection_run(prepared)


def _persist_evidence(result: dict, *, batch_id: str | None, scope: str, asset_id: str) -> None:
    store = stores.batch_store
    sections = (
        "asset_role",
        "quality",
        "colors",
        "detections",
        "classification",
        "segmentation",
        "ocr",
        "landmarks",
        "spatial",
    )
    for section in sections:
        value = result.get(section)
        if not isinstance(value, dict):
            continue
        confidence = None
        if section == "detections":
            values = [item.get("confidence") for item in value.get("detections") or []]
            values = [item for item in values if isinstance(item, (int, float))]
            confidence = round(sum(values) / len(values), 4) if values else None
        if section == "classification":
            raw_model = value.get("model")
            model_name = raw_model.get("id") if isinstance(raw_model, dict) else raw_model
        else:
            raw_model = value.get("model") or value.get("engine")
            model_name = raw_model if isinstance(raw_model, str) else json.dumps(raw_model) if raw_model else None
        store.add_evidence(
            batch_id=batch_id,
            scope=scope,
            asset_id=asset_id,
            processor=section,
            model_name=model_name,
            evidence_type=section,
            confidence=confidence,
            result=value,
            duration_ms=result.get("duration_ms"),
        )


# ------------------------------------------------------------------- batch


def _run_batch_asset(payload: dict) -> dict:
    store = stores.batch_store
    batch_id = payload["batch_id"]
    asset_id = payload.get("asset_id")
    state = store.get(batch_id)
    if state is None:
        raise ValueError("Batch is missing.")
    if not asset_id:
        return _rebuild(batch_id)

    asset = store.asset_record(batch_id, asset_id)
    if asset is None:
        raise ValueError("Batch asset is missing.")
    data = _read(store, asset)
    store.update_asset_processing(asset.id, status="processing")

    if asset.kind in IMAGE_KINDS:
        return _process_image_asset(batch_id, asset, data, payload=payload)
    if asset.kind in DOCUMENT_KINDS:
        return _process_document_asset(batch_id, asset, data)
    store.update_asset_processing(
        asset.id, status="unsupported", error=f"No processor for kind '{asset.kind}'."
    )
    _refresh_batch_status(batch_id)
    return {"status": "unsupported", "asset_id": asset.id}


def _process_document_asset(batch_id: str, asset: BatchAsset, data: bytes) -> dict:
    store = stores.batch_store
    ext = _ext(asset)
    extraction = extract_document(ext, data)
    store.update_asset_processing(
        asset.id,
        status=extraction["status"],
        extracted_text=extraction["text"],
        extracted_meta=extraction["meta"],
        error=extraction["error"],
    )
    result = _rebuild(batch_id)
    result.update({"asset_id": asset.id, "kind": asset.kind, "extraction": extraction["status"]})
    _refresh_batch_status(batch_id)
    return result


def _process_image_asset(
    batch_id: str,
    asset: BatchAsset,
    data: bytes,
    *,
    payload: dict | None = None,
) -> dict:
    store = stores.batch_store
    result = _analyze(
        data,
        context={
            "source": "batch",
            "category": asset.kind,
            "mime_type": asset.mime_type,
        },
    )
    _persist_detection_evidence(
        result,
        scope="batch",
        session_id=None,
        batch_id=batch_id,
        asset_id=asset.id,
        job_id=payload.get("id") if payload else None,
        job_attempt=payload.get("attempt") if payload else None,
    )
    store.clear_evidence(asset_id=asset.id)
    if result.get("status") == "ok":
        _persist_evidence(result, batch_id=batch_id, scope="batch", asset_id=asset.id)
        flags = result.get("quality", {}).get("flags") or []
        status = "needs_review" if len(flags) >= 2 else "ready"
        meta = {
            "width": result.get("image", {}).get("width"),
            "height": result.get("image", {}).get("height"),
            "orientation": result.get("image", {}).get("orientation"),
            "quality_flags": flags,
            "people": result.get("detections", {}).get("counts", {}).get("person", 0),
            "objects": len(result.get("detections", {}).get("detections") or []),
            "ocr_chars": len(result.get("ocr", {}).get("text") or ""),
            "modules": result.get("engine", {}).get("modules", {}),
        }
        store.update_asset_processing(
            asset.id, status=status, extracted_meta=meta, error=None
        )
    else:
        store.update_asset_processing(
            asset.id, status="failed", error=result.get("error") or "Visual analysis failed."
        )

    rebuilt = _rebuild(batch_id)
    rebuilt.update({"asset_id": asset.id, "kind": asset.kind, "analysis": result.get("status")})
    _refresh_batch_status(batch_id)
    return rebuilt


# --------------------------------------------------------------- rebuild


def _rebuild(batch_id: str) -> dict:
    store = stores.batch_store
    assets = store.active_assets(batch_id)
    by_kind: dict[str, list[BatchAsset]] = {}
    for asset in assets:
        by_kind.setdefault(asset.kind, []).append(asset)

    screenplay_scenes: list[dict] = []
    for asset in by_kind.get("screenplay_script", []):
        if asset.extracted_text:
            screenplay_scenes.extend(
                docs.parse_screenplay(
                    asset.extracted_text,
                    asset_id=asset.id,
                    filename=asset.original_filename,
                )
            )

    structured_scenes: list[dict] = []
    for asset in by_kind.get("structured_script", []):
        text = asset.extracted_text or ""
        ext = _ext(asset)
        if ext == ".json":
            structured_scenes.extend(
                docs.parse_structured_json(
                    text, asset_id=asset.id, filename=asset.original_filename
                )
            )
        elif ext in {".xlsx", ".csv"}:
            try:
                structured_scenes.extend(
                    docs.parse_structured_table(
                        ext,
                        store.asset_path(asset).read_bytes(),
                        asset_id=asset.id,
                        filename=asset.original_filename,
                    )
                )
            except Exception:
                # A table parse failure stays visible on the asset and must
                # not erase the screenplay or shot-division extraction.
                continue

    characters: list[dict] = []
    environments: list[dict] = []
    for kind in ("character_description", "environment_description", "supporting_knowledge"):
        for asset in by_kind.get(kind, []):
            if not asset.extracted_text:
                continue
            parsed = docs.parse_descriptions(
                asset.extracted_text,
                asset_id=asset.id,
                filename=asset.original_filename,
                kind=kind,
            )
            if kind == "character_description":
                characters.extend(parsed)
            elif kind == "environment_description":
                environments.extend(parsed)
            elif parsed:
                # Supporting documents have no reliable type signal; use the
                # filename as the only hint and never invent missing fields.
                lowered = (asset.original_filename or "").lower()
                if "environment" in lowered or "location" in lowered or "set" in lowered:
                    environments.extend(parsed)
                else:
                    characters.extend(parsed)

    shots: list[dict] = []
    for kind in ("mastershot_excel", "production_shots_excel"):
        for asset in by_kind.get(kind, []):
            ext = _ext(asset)
            if ext not in {".xlsx", ".csv"}:
                continue
            try:
                shots.extend(
                    docs.parse_shot_table(
                        ext,
                        store.asset_path(asset).read_bytes(),
                        asset_id=asset.id,
                        filename=asset.original_filename,
                        kind=kind,
                    )
                )
            except Exception:
                continue

    scenes, conflicts = docs.merge_scene_sources(
        structured_scenes, screenplay_scenes, shots
    )
    scenes = _dedupe_scenes(scenes)

    known_characters = [item["name"] for item in characters]
    known_environments = [item["name"] for item in environments]
    references: list[dict] = []
    for kind, entity_type, known in (
        ("character_reference", "character", known_characters),
        ("environment_reference", "environment", known_environments),
    ):
        for asset in by_kind.get(kind, []):
            name = docs.entity_hint(asset.original_filename, known)
            references.append(
                {
                    "entity_type": entity_type if name else "asset",
                    "entity_name": name or docs.filename_entity(asset.original_filename),
                    "asset_id": asset.id,
                    "reference_type": kind,
                    "description": "Local reference image",
                }
            )
    for asset in by_kind.get("mastershot_image", []):
        references.append(
            {
                "entity_type": "mastershot",
                "entity_name": docs.filename_entity(asset.original_filename),
                "asset_id": asset.id,
                "reference_type": "mastershot_image",
                "description": "Mastershot composition reference",
            }
        )

    store.replace_intelligence(
        batch_id,
        scenes=scenes,
        characters=characters,
        environments=environments,
        shots=shots,
        references=references,
    )
    store.set_intelligence_meta(
        batch_id,
        {
            "conflicts": conflicts,
            "sources": {
                "structured_scenes": len(structured_scenes),
                "screenplay_scenes": len(screenplay_scenes),
                "shots": len(shots),
                "characters": len(characters),
                "environments": len(environments),
                "references": len(references),
            },
        },
    )

    return {
        "status": "ok",
        "scenes": len(scenes),
        "characters": len(characters),
        "environments": len(environments),
        "shots": len(shots),
        "references": len(references),
        "conflicts": conflicts,
    }


def _dedupe_scenes(scenes: list[dict]) -> list[dict]:
    seen: dict[int, dict] = {}
    ordered: list[dict] = []
    for scene in scenes:
        index = int(scene.get("scene_index") or 0)
        if index in seen:
            existing = seen[index]
            for key in ("characters", "description", "environment_name"):
                if not existing.get(key) and scene.get(key):
                    existing[key] = scene[key]
            continue
        seen[index] = scene
        ordered.append(scene)
    ordered.sort(key=lambda item: int(item.get("scene_index") or 0))
    for position, scene in enumerate(ordered, start=1):
        if not scene.get("scene_index"):
            scene["scene_index"] = position
    return ordered


def _refresh_batch_status(batch_id: str) -> None:
    store = stores.batch_store
    state = store.get(batch_id)
    if state is None:
        return
    assets = state.assets
    if not assets:
        store.set_status(state, "draft")
        return
    if any(asset.processing_status in {"queued", "processing", "uploaded"} for asset in assets):
        store.set_status(state, "processing")
        return
    scenes = store.list_scenes(batch_id)
    if any(asset.processing_status in {"failed", "needs_review"} for asset in assets) or not scenes:
        store.set_status(state, "needs_review")
        return
    store.set_status(state, "ready")

