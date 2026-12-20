import io
import json
import zipfile
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse

from app.config import ALLOWED_IMAGE_TYPES, MAX_DOCUMENT_BYTES, MAX_IMAGE_BYTES
from app.schemas.batch_schema import (
    BatchAsset,
    BatchCharacter,
    BatchDetail,
    BatchEnvironment,
    BatchJob,
    BatchListItem,
    BatchListResponse,
    BatchMessage,
    BatchMessageExchange,
    BatchMessageRequest,
    BatchPrompt,
    BatchPromptRequest,
    BatchReference,
    BatchScene,
    BatchShot,
    SceneDetail,
)
from app.services import batch_chat
from app.services import prompt_engine
from app.schemas.detection_schema import (
    DetectionEvidenceResponse,
    DetectionRunListResponse,
    evidence_response as _evidence_schema,
    run_summary as _run_summary,
)
from app.services.batches import (
    BatchAsset as AssetRecord,
    BatchCharacter as CharacterRecord,
    BatchEnvironment as EnvironmentRecord,
    BatchJob as JobRecord,
    BatchMessage as MessageRecord,
    BatchPrompt as PromptRecord,
    BatchReference as ReferenceRecord,
    BatchScene as SceneRecord,
    BatchShot as ShotRecord,
    BatchState,
)
from app.services.documents import EXT_MIME, sanitize_filename
from app.services.prompt_engine.scene_context import build_context
from app.services.queue import queue
from app.services.stores import batch_store as store

router = APIRouter(prefix="/api/batches", tags=["batches"])

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
SCRIPT_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}
STRUCTURED_EXTENSIONS = {".json", ".xlsx", ".csv"}
DESCRIPTION_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".json"}
SHEET_EXTENSIONS = {".xlsx", ".csv"}

CATEGORIES: dict[str, dict] = {
    "scripts": {
        "label": "Scripts",
        "kinds": {
            "screenplay_script": SCRIPT_EXTENSIONS,
            "structured_script": STRUCTURED_EXTENSIONS,
        },
    },
    "descriptions": {
        "label": "Character & Environment Description",
        "kinds": {
            "character_description": DESCRIPTION_EXTENSIONS,
            "environment_description": DESCRIPTION_EXTENSIONS,
            "supporting_knowledge": DESCRIPTION_EXTENSIONS,
        },
    },
    "references": {
        "label": "Character & Environment References",
        "kinds": {
            "character_reference": IMAGE_EXTENSIONS,
            "environment_reference": IMAGE_EXTENSIONS,
        },
    },
    "mastershot_excel": {
        "label": "Mastershot Excel",
        "kinds": {"mastershot_excel": SHEET_EXTENSIONS},
    },
    "mastershot_images": {
        "label": "Mastershot Images",
        "kinds": {"mastershot_image": IMAGE_EXTENSIONS},
    },
    "production_shots_excel": {
        "label": "Production Shots Excel",
        "kinds": {"production_shots_excel": SHEET_EXTENSIONS},
    },
}
TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".json"}


def _require(batch_id: str) -> BatchState:
    state = store.get(batch_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Batch not found.")
    return state


def _meta(value: str | None) -> dict | None:
    if not value:
        return None
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _asset_schema(record: AssetRecord) -> BatchAsset:
    return BatchAsset(
        id=record.id,
        category=record.category,
        kind=record.kind,
        original_filename=record.original_filename,
        mime_type=record.mime_type,
        size_bytes=record.size_bytes,
        uploaded_at=record.uploaded_at,
        processing_status=record.processing_status,
        is_active=record.is_active,
        error=record.error,
        extracted_chars=len(record.extracted_text or ""),
        document_meta=_meta(record.extracted_meta),
    )


def _message_schema(record: MessageRecord) -> BatchMessage:
    return BatchMessage(
        id=record.id,
        role=record.role,
        text=record.text,
        created_at=record.created_at,
        prompt_id=record.prompt_id,
    )


def _scene_schema(record: SceneRecord) -> BatchScene:
    return BatchScene(
        id=record.id,
        scene_index=record.scene_index,
        scene_key=record.scene_key,
        scene_heading=record.scene_heading,
        location=record.location,
        time_of_day=record.time_of_day,
        description=record.description,
        environment_name=record.environment_name,
        characters=record.characters,
        source_asset_id=record.source_asset_id,
        source_reference=record.source_reference,
        source_kind=record.source_kind,
    )


def _character_schema(record: CharacterRecord) -> BatchCharacter:
    return BatchCharacter(
        id=record.id,
        name=record.name,
        description=record.description,
        appearance=record.appearance,
        costume=record.costume,
        accessories=record.accessories,
        continuity_rules=record.continuity_rules,
        source_reference=record.source_reference,
    )


def _environment_schema(record: EnvironmentRecord) -> BatchEnvironment:
    return BatchEnvironment(
        id=record.id,
        name=record.name,
        description=record.description,
        layout=record.layout,
        lighting=record.lighting,
        atmosphere=record.atmosphere,
        continuity_rules=record.continuity_rules,
        source_reference=record.source_reference,
    )


def _shot_schema(record: ShotRecord) -> BatchShot:
    return BatchShot(
        id=record.id,
        scene_id=record.scene_id,
        scene_index=record.scene_index,
        shot_key=record.shot_key,
        shot_index=record.shot_index,
        shot_type=record.shot_type,
        camera_angle=record.camera_angle,
        camera_position=record.camera_position,
        camera_movement=record.camera_movement,
        framing=record.framing,
        composition=record.composition,
        action=record.action,
        characters=record.characters,
        prompt_text=record.prompt_text,
        source_row=record.source_row,
        source_sheet=record.source_sheet,
    )


def _reference_schema(record: ReferenceRecord) -> BatchReference:
    return BatchReference(
        id=record.id,
        entity_type=record.entity_type,
        entity_name=record.entity_name,
        entity_id=record.entity_id,
        asset_id=record.asset_id,
        reference_type=record.reference_type,
        description=record.description,
    )


def _job_schema(record: JobRecord) -> BatchJob:
    return BatchJob(
        id=record.id,
        batch_id=record.batch_id,
        asset_id=record.asset_id,
        scope=record.scope,
        stage=record.stage,
        status=record.status,
        attempts=record.attempts,
        error=record.error,
        created_at=record.created_at,
        started_at=record.started_at,
        finished_at=record.finished_at,
        duration_ms=record.duration_ms,
        result=record.result,
    )


def _prompt_schema(record: PromptRecord) -> BatchPrompt:
    return BatchPrompt(
        id=record.id,
        scene_id=record.scene_id,
        scene_index=record.scene_index,
        request_text=record.request_text,
        status=record.status,
        output_text=record.output_text,
        meta=record.meta,
        created_at=record.created_at,
    )


def _detail(state: BatchState) -> BatchDetail:
    meta = store.get_intelligence_meta(state.id)
    conflicts = meta.get("conflicts") if isinstance(meta.get("conflicts"), list) else []
    return BatchDetail(
        batch_id=state.id,
        title=state.title(),
        created_at=state.created_at,
        updated_at=state.updated_at,
        status=state.status,
        assets=[_asset_schema(item) for item in state.assets],
        messages=[_message_schema(item) for item in state.messages],
        scene_count=len(store.list_scenes(state.id)),
        prompt_count=len(store.list_prompts(state.id, limit=1000)),
        conflicts=conflicts,
    )


# ------------------------------------------------------------------ batches


@router.get("", response_model=BatchListResponse)
async def list_batches(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> BatchListResponse:
    listings, total = store.list_summaries(limit, offset)
    return BatchListResponse(
        items=[
            BatchListItem(
                batch_id=item.id,
                title=item.title,
                created_at=item.created_at,
                updated_at=item.updated_at,
                status=item.status,
                asset_count=item.asset_count,
                scene_count=item.scene_count,
                message_count=item.message_count,
                prompt_count=item.prompt_count,
                latest_message=item.latest_message,
            )
            for item in listings
        ],
        total=total,
    )


@router.post("", response_model=BatchDetail, status_code=201)
async def create_batch() -> BatchDetail:
    return _detail(store.create())


@router.get("/{batch_id}", response_model=BatchDetail)
async def get_batch(batch_id: str) -> BatchDetail:
    return _detail(_require(batch_id))


@router.delete("/{batch_id}", status_code=204)
async def delete_batch(batch_id: str) -> Response:
    _require(batch_id)
    store.delete(batch_id)
    return Response(status_code=204)


# ------------------------------------------------------------------- assets


async def _validate_upload(kind: str, upload: UploadFile) -> tuple[bytes, str, str]:
    category = next(
        (name for name, meta in CATEGORIES.items() if kind in meta["kinds"]), None
    )
    if category is None:
        raise HTTPException(status_code=400, detail=f"kind: unsupported '{kind}'.")
    extensions = CATEGORIES[category]["kinds"][kind]
    ext = Path(upload.filename or "").suffix.lower()
    if ext == ".xls":
        raise HTTPException(
            status_code=415,
            detail="Legacy .xls is not supported. Save the workbook as .xlsx.",
        )
    if ext not in extensions:
        raise HTTPException(
            status_code=415,
            detail=f"{kind}: unsupported format '{ext or 'unknown'}'. Use {', '.join(sorted(extensions))}.",
        )

    limit = MAX_IMAGE_BYTES if ext in IMAGE_EXTENSIONS else MAX_DOCUMENT_BYTES
    if upload.size is not None and upload.size > limit:
        raise HTTPException(
            status_code=413, detail=f"File exceeds the {limit // (1024 * 1024)} MB limit."
        )
    data = await upload.read()
    if not data:
        raise HTTPException(status_code=400, detail="File is empty.")
    if len(data) > limit:
        raise HTTPException(
            status_code=413, detail=f"File exceeds the {limit // (1024 * 1024)} MB limit."
        )

    if ext in IMAGE_EXTENSIONS:
        if upload.content_type not in ALLOWED_IMAGE_TYPES:
            raise HTTPException(
                status_code=415,
                detail=f"{kind}: unsupported image type '{upload.content_type}'.",
            )
        return data, ext, upload.content_type

    if ext == ".pdf" and not data.lstrip().startswith(b"%PDF-"):
        raise HTTPException(status_code=415, detail="File content is not a valid PDF.")
    if ext in {".docx", ".xlsx"}:
        if not zipfile.is_zipfile(io.BytesIO(data)):
            raise HTTPException(status_code=415, detail=f"File content is not a valid {ext}.")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            required = "word/document.xml" if ext == ".docx" else "xl/workbook.xml"
            if required not in archive.namelist():
                raise HTTPException(
                    status_code=415, detail=f"File content is not a valid {ext}."
                )
    if ext in TEXT_EXTENSIONS:
        try:
            data.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                data.decode("cp1252")
            except UnicodeDecodeError:
                raise HTTPException(
                    status_code=415,
                    detail="File is not readable UTF-8/Windows-1252 text.",
                )
    return data, ext, EXT_MIME[ext]


@router.post("/{batch_id}/assets", response_model=BatchAsset, status_code=201)
async def upload_asset(
    batch_id: str,
    category: str = Form(...),
    kind: str = Form(...),
    file: UploadFile = File(...),
    replaces: str | None = Form(None),
    active: bool = Form(True),
) -> BatchAsset:
    state = _require(batch_id)
    meta = CATEGORIES.get(category)
    if meta is None:
        raise HTTPException(
            status_code=400,
            detail=f"category: must be one of {', '.join(sorted(CATEGORIES))}.",
        )
    if kind not in meta["kinds"]:
        raise HTTPException(
            status_code=400,
            detail=f"kind: must be one of {', '.join(sorted(meta['kinds']))} for {category}.",
        )
    if replaces and state.asset(replaces) is None:
        raise HTTPException(status_code=400, detail="replaces: unknown asset for this batch.")

    data, ext, mime_type = await _validate_upload(kind, file)
    filename = sanitize_filename(file.filename, kind, ext)
    try:
        record = store.add_asset(
            state,
            category=category,
            kind=kind,
            original_filename=filename,
            ext=ext,
            mime_type=mime_type,
            data=data,
            processing_status="uploaded",
            replaces=replaces,
            is_active=active,
        )
    except KeyError:
        raise HTTPException(status_code=400, detail="replaces: unknown asset for this batch.")

    job = store.create_job(scope="batch", stage="ingest", batch_id=batch_id, asset_id=record.id)
    store.set_status(state, "processing")
    queue.enqueue(job.id)
    return _asset_schema(record)


@router.get("/{batch_id}/assets", response_model=list[BatchAsset])
async def list_assets(batch_id: str) -> list[BatchAsset]:
    return [_asset_schema(item) for item in _require(batch_id).assets]


@router.get("/{batch_id}/assets/{asset_id}")
async def download_asset(batch_id: str, asset_id: str) -> FileResponse:
    record = store.asset_record(batch_id, asset_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Asset not found in this batch.")
    path = store.asset_path(record)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Stored asset is missing on disk.")
    return FileResponse(path, media_type=record.mime_type, filename=record.original_filename)


def _owned_asset(batch_id: str, asset_id: str) -> None:
    _require(batch_id)
    if store.asset_record(batch_id, asset_id) is None:
        raise HTTPException(status_code=404, detail="Asset not found in this batch.")


def _batch_run(asset_id: str, batch_id: str, run_id: str | None):
    if run_id:
        run = store.get_detection_run(
            run_id, scope="batch", asset_id=asset_id, batch_id=batch_id
        )
        if run is None:
            raise HTTPException(
                status_code=404, detail="Detection run not found for this asset."
            )
        return run
    run = store.latest_detection_run(scope="batch", asset_id=asset_id, batch_id=batch_id)
    if run is None:
        raise HTTPException(
            status_code=404, detail="No detection evidence for this asset yet."
        )
    return run


def _batch_evidence(batch_id: str, asset_id: str, run_id: str | None):
    _owned_asset(batch_id, asset_id)
    run = _batch_run(asset_id, batch_id, run_id)
    latest = store.latest_detection_run(scope="batch", asset_id=asset_id, batch_id=batch_id)
    objects = store.list_detection_objects(run)
    return _evidence_schema(run, objects, latest_id=latest.id if latest else None)


@router.get(
    "/{batch_id}/assets/{asset_id}/detections",
    response_model=DetectionEvidenceResponse,
)
async def get_asset_detections(
    batch_id: str,
    asset_id: str,
    run_id: str | None = Query(None),
) -> DetectionEvidenceResponse:
    return _batch_evidence(batch_id, asset_id, run_id)


@router.get(
    "/{batch_id}/assets/{asset_id}/detection-runs",
    response_model=DetectionRunListResponse,
)
async def list_asset_detection_runs(
    batch_id: str,
    asset_id: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> DetectionRunListResponse:
    _owned_asset(batch_id, asset_id)
    runs, total = store.list_detection_runs(
        scope="batch",
        asset_id=asset_id,
        batch_id=batch_id,
        limit=limit,
        offset=offset,
    )
    latest = store.latest_detection_run(scope="batch", asset_id=asset_id, batch_id=batch_id)
    latest_id = latest.id if latest else None
    return DetectionRunListResponse(
        scope="batch",
        batch_id=batch_id,
        asset_id=asset_id,
        latest_run_id=latest_id,
        total=total,
        items=[_run_summary(run, latest_id=latest_id) for run in runs],
    )


@router.get(
    "/{batch_id}/assets/{asset_id}/detection-runs/{run_id}",
    response_model=DetectionEvidenceResponse,
)
async def get_asset_detection_run(
    batch_id: str, asset_id: str, run_id: str
) -> DetectionEvidenceResponse:
    return _batch_evidence(batch_id, asset_id, run_id)


@router.delete("/{batch_id}/assets/{asset_id}", status_code=204)
async def delete_asset(batch_id: str, asset_id: str) -> Response:
    state = _require(batch_id)
    if not store.remove_asset(state, asset_id):
        raise HTTPException(status_code=404, detail="Asset not found in this batch.")
    return Response(status_code=204)


@router.post("/{batch_id}/assets/{asset_id}/activate", response_model=list[BatchAsset])
async def activate_asset(batch_id: str, asset_id: str) -> list[BatchAsset]:
    state = _require(batch_id)
    if not store.activate_asset(state, asset_id):
        raise HTTPException(status_code=404, detail="Asset not found in this batch.")
    return [_asset_schema(item) for item in store.list_assets(batch_id)]


# --------------------------------------------------------------- processing


@router.post("/{batch_id}/process", response_model=list[BatchJob])
async def process_batch(batch_id: str) -> list[BatchJob]:
    state = _require(batch_id)
    jobs = store.list_jobs(batch_id=batch_id, limit=500)
    busy_assets = {
        job.asset_id for job in jobs if job.status in {"queued", "processing"} and job.asset_id
    }
    created: list[BatchJob] = []
    for asset in state.assets:
        if asset.id in busy_assets:
            continue
        if asset.processing_status not in {"uploaded", "failed", "needs_review"}:
            continue
        created.append(
            store.create_job(scope="batch", stage="ingest", batch_id=batch_id, asset_id=asset.id)
        )
    if not created and not store.list_scenes(batch_id):
        created.append(
            store.create_job(scope="batch", stage="rebuild", batch_id=batch_id, asset_id=None)
        )
    for job in created:
        queue.enqueue(job.id)
    if created:
        store.set_status(state, "processing")
    return [_job_schema(job) for job in created]


@router.get("/{batch_id}/processing", response_model=list[BatchJob])
async def list_processing(
    batch_id: str, limit: int = Query(100, ge=1, le=500)
) -> list[BatchJob]:
    _require(batch_id)
    return [_job_schema(job) for job in store.list_jobs(batch_id=batch_id, limit=limit)]


@router.get("/{batch_id}/processing/{job_id}", response_model=BatchJob)
async def get_processing(batch_id: str, job_id: str) -> BatchJob:
    job = store.get_job(job_id)
    if job is None or job.batch_id != batch_id:
        raise HTTPException(status_code=404, detail="Processing job not found.")
    return _job_schema(job)


@router.post("/{batch_id}/processing/{job_id}/retry", response_model=BatchJob)
async def retry_processing(batch_id: str, job_id: str) -> BatchJob:
    job = store.get_job(job_id)
    if job is None or job.batch_id != batch_id:
        raise HTTPException(status_code=404, detail="Processing job not found.")
    store.queue_job_again(job_id)
    queue.enqueue(job_id)
    refreshed = store.get_job(job_id)
    return _job_schema(refreshed)


# --------------------------------------------------- production intelligence


@router.get("/{batch_id}/scenes", response_model=list[BatchScene])
async def list_scenes(batch_id: str) -> list[BatchScene]:
    _require(batch_id)
    return [_scene_schema(item) for item in store.list_scenes(batch_id)]


@router.get("/{batch_id}/scenes/{scene_ref}", response_model=SceneDetail)
async def get_scene(batch_id: str, scene_ref: str) -> SceneDetail:
    _require(batch_id)
    context = build_context(store, batch_id, scene_ref)
    if context is None:
        raise HTTPException(status_code=404, detail="Scene not found.")
    references = [
        item
        for group in ("character", "environment", "mastershot")
        for item in context.references.get(group, [])
    ]
    return SceneDetail(
        scene=_scene_schema(context.scene),
        characters=[_character_schema(item) for item in context.characters],
        environment=_environment_schema(context.environment) if context.environment else None,
        shots=[_shot_schema(item) for item in context.shots],
        references=[_reference_schema(item) for item in references],
        conflicts=context.conflicts,
        warnings=context.warnings,
        status=context.status,
    )


@router.get("/{batch_id}/scenes/{scene_ref}/characters", response_model=list[BatchCharacter])
async def scene_characters(batch_id: str, scene_ref: str) -> list[BatchCharacter]:
    context = build_context(store, batch_id, scene_ref)
    if context is None:
        raise HTTPException(status_code=404, detail="Scene not found.")
    return [_character_schema(item) for item in context.characters]


@router.get("/{batch_id}/scenes/{scene_ref}/environment", response_model=BatchEnvironment | None)
async def scene_environment(batch_id: str, scene_ref: str):
    context = build_context(store, batch_id, scene_ref)
    if context is None:
        raise HTTPException(status_code=404, detail="Scene not found.")
    return _environment_schema(context.environment) if context.environment else None


@router.get("/{batch_id}/scenes/{scene_ref}/shots", response_model=list[BatchShot])
async def scene_shots(batch_id: str, scene_ref: str) -> list[BatchShot]:
    context = build_context(store, batch_id, scene_ref)
    if context is None:
        raise HTTPException(status_code=404, detail="Scene not found.")
    return [_shot_schema(item) for item in context.shots]


@router.get("/{batch_id}/intelligence")
async def intelligence(batch_id: str) -> dict:
    _require(batch_id)
    meta = store.get_intelligence_meta(batch_id)
    return {
        "batch_id": batch_id,
        "characters": [_character_schema(item).model_dump() for item in store.list_characters(batch_id)],
        "environments": [
            _environment_schema(item).model_dump() for item in store.list_environments(batch_id)
        ],
        "references": [_reference_schema(item).model_dump() for item in store.list_references(batch_id)],
        "conflicts": meta.get("conflicts") or [],
        "sources": meta.get("sources") or {},
    }


# ------------------------------------------------------------------ prompts


@router.post("/{batch_id}/scenes/{scene_ref}/prompts", response_model=BatchPrompt, status_code=201)
async def generate_scene_prompts(
    batch_id: str, scene_ref: str, payload: BatchPromptRequest | None = None
) -> BatchPrompt:
    _require(batch_id)
    result = prompt_engine.generate_prompt(store, batch_id, scene_ref)
    if result is None:
        raise HTTPException(status_code=404, detail="Scene not found.")
    record = store.add_prompt(
        batch_id,
        scene_id=result["meta"].get("scene_id"),
        scene_index=result["meta"].get("scene_index"),
        request_text=(payload.request if payload else "") or f"Prompts for scene {scene_ref}",
        status=result["status"],
        output_text=result["output"],
        meta=result["meta"],
    )
    return _prompt_schema(record)


@router.get("/{batch_id}/prompts", response_model=list[BatchPrompt])
async def list_prompts(
    batch_id: str, limit: int = Query(50, ge=1, le=200)
) -> list[BatchPrompt]:
    _require(batch_id)
    return [_prompt_schema(item) for item in store.list_prompts(batch_id, limit=limit)]


@router.get("/{batch_id}/prompts/{prompt_id}", response_model=BatchPrompt)
async def get_prompt(batch_id: str, prompt_id: str) -> BatchPrompt:
    record = store.get_prompt(batch_id, prompt_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Prompt generation not found.")
    return _prompt_schema(record)


# ------------------------------------------------------------------- chat


@router.get("/{batch_id}/history", response_model=list[BatchMessage])
async def get_history(batch_id: str) -> list[BatchMessage]:
    return [_message_schema(item) for item in _require(batch_id).messages]


@router.post("/{batch_id}/messages", response_model=BatchMessageExchange)
async def post_message(batch_id: str, payload: BatchMessageRequest) -> BatchMessageExchange:
    state = _require(batch_id)
    message = payload.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="message: must not be blank.")
    user_message, assistant_message, prompt = await batch_chat.reply(store, state, message)
    return BatchMessageExchange(
        user_message=_message_schema(user_message),
        assistant_message=_message_schema(assistant_message),
        prompt=_prompt_schema(prompt) if prompt else None,
    )
