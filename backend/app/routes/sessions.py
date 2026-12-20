from typing import get_args

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse

from app.config import CV_AUTO_ANALYZE_QUERY
from app.schemas.batch_schema import (
    AssetAnalysisList,
    AssetAnalysisRecord,
)
from app.schemas.chat_schema import (
    AssetRole,
    ChatMessage,
    ImageAsset,
    MessageExchange,
    MessageRequest,
    PromptUpdate,
    SessionListItem,
    SessionListResponse,
    SessionReportItem,
    SessionSummary,
)
from app.schemas.detection_schema import (
    DetectionEvidenceResponse,
    DetectionRunListResponse,
    evidence_response as _evidence_schema,
    run_summary,
)
from app.services import chat
from app.services.batches import AssetAnalysis
from app.services.chat import ChatContextError
from app.services.sessions import SessionState
from app.services.stores import batch_store, session_store
from app.services.uploads import validate_image
from app.services.vision import VisionError

router = APIRouter(prefix="/api/sessions", tags=["sessions"])
store = session_store

ASSET_ROLES = set(get_args(AssetRole))


def _require(session_id: str) -> SessionState:
    state = store.get(session_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Session not found or expired.")
    return state


def _summary(state: SessionState) -> SessionSummary:
    return SessionSummary(
        session_id=state.id,
        created_at=state.created_at,
        updated_at=state.updated_at,
        original_prompt=state.original_prompt,
        assets=state.assets,
        messages=state.messages,
    )


def _analysis_schema(record: AssetAnalysis) -> AssetAnalysisRecord:
    return AssetAnalysisRecord(
        id=record.id,
        asset_id=record.asset_id,
        status=record.status,
        evidence=record.evidence,
        error=record.error,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def _queue_analysis(session_id: str, asset_id: str) -> AssetAnalysis:
    analyses = {item.asset_id: item for item in batch_store.list_asset_analyses(session_id)}
    current = analyses.get(asset_id)
    busy = any(
        job.asset_id == asset_id and job.status in {"queued", "processing"}
        for job in batch_store.list_jobs(session_id=session_id, limit=200)
    )
    if busy and current is not None:
        return current
    analysis = batch_store.start_asset_analysis(session_id, asset_id)
    job = batch_store.create_job(
        scope="query", stage="analyze", session_id=session_id, asset_id=asset_id
    )
    from app.services.queue import queue

    queue.enqueue(job.id)
    return analysis


@router.get("", response_model=SessionListResponse)
async def list_sessions(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> SessionListResponse:
    listings, total = store.list_summaries(limit, offset)
    return SessionListResponse(
        items=[
            SessionListItem(
                session_id=item.id,
                title=item.title,
                created_at=item.created_at,
                updated_at=item.updated_at,
                asset_count=item.asset_count,
                message_count=item.message_count,
                report_count=item.report_count,
                latest_message=item.latest_message,
            )
            for item in listings
        ],
        total=total,
    )


@router.post("", response_model=SessionSummary, status_code=201)
async def create_session() -> SessionSummary:
    return _summary(store.create())


@router.get("/{session_id}", response_model=SessionSummary)
async def get_session(session_id: str) -> SessionSummary:
    return _summary(_require(session_id))


@router.patch("/{session_id}", response_model=SessionSummary)
async def update_session(session_id: str, update: PromptUpdate) -> SessionSummary:
    state = _require(session_id)
    store.set_prompt(state, update.original_prompt.strip())
    return _summary(state)


@router.get("/{session_id}/history", response_model=list[ChatMessage])
async def get_history(session_id: str) -> list[ChatMessage]:
    return _require(session_id).messages


@router.get("/{session_id}/reports", response_model=list[SessionReportItem])
async def get_reports(session_id: str) -> list[SessionReportItem]:
    state = _require(session_id)
    return [
        SessionReportItem(message_id=message.id, created_at=message.created_at, report=message.report)
        for message in state.messages
        if message.report is not None
    ]


@router.post("/{session_id}/messages", response_model=MessageExchange)
async def post_message(session_id: str, payload: MessageRequest) -> MessageExchange:
    state = _require(session_id)
    message = payload.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="message: must not be blank.")
    try:
        return await chat.reply(store, state, message, payload.asset_ids)
    except ChatContextError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except VisionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))


@router.post("/{session_id}/images", response_model=ImageAsset, status_code=201)
async def add_image(
    session_id: str,
    role: str = Form(...),
    file: UploadFile = File(...),
    replaces: str | None = Form(None),
) -> ImageAsset:
    state = _require(session_id)
    if role not in ASSET_ROLES:
        raise HTTPException(
            status_code=400,
            detail=f"role: must be one of {', '.join(sorted(ASSET_ROLES))}.",
        )
    if replaces and store.asset(state, replaces) is None:
        raise HTTPException(status_code=400, detail="replaces: unknown asset for this session.")

    data, mime_type = await validate_image(role, file)
    asset = store.add_asset(
        state,
        role=role,
        filename=file.filename or "",
        mime_type=mime_type,
        data=data,
        replaces=replaces,
    )
    if replaces:
        batch_store.delete_detection_runs(
            scope="query", session_id=state.id, asset_id=replaces
        )
    if CV_AUTO_ANALYZE_QUERY:
        _queue_analysis(state.id, asset.id)
    return asset


@router.get("/{session_id}/images/{asset_id}")
async def get_image(session_id: str, asset_id: str) -> FileResponse:
    state = _require(session_id)
    asset = store.asset(state, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Image not found in this session.")
    return FileResponse(store.asset_path(state, asset), media_type=asset.mime_type)


@router.post(
    "/{session_id}/images/{asset_id}/analyze",
    response_model=AssetAnalysisRecord,
    status_code=202,
)
async def analyze_image(session_id: str, asset_id: str) -> AssetAnalysisRecord:
    state = _require(session_id)
    if store.asset(state, asset_id) is None:
        raise HTTPException(status_code=404, detail="Image not found in this session.")
    return _analysis_schema(_queue_analysis(state.id, asset_id))


@router.get(
    "/{session_id}/images/{asset_id}/analysis",
    response_model=AssetAnalysisRecord,
)
async def get_image_analysis(session_id: str, asset_id: str) -> AssetAnalysisRecord:
    state = _require(session_id)
    if store.asset(state, asset_id) is None:
        raise HTTPException(status_code=404, detail="Image not found in this session.")
    analysis = batch_store.get_asset_analysis(state.id, asset_id)
    if analysis is None:
        raise HTTPException(status_code=404, detail="No local analysis for this image yet.")
    return _analysis_schema(analysis)


@router.get("/{session_id}/analyses", response_model=AssetAnalysisList)
async def list_analyses(session_id: str) -> AssetAnalysisList:
    state = _require(session_id)
    return AssetAnalysisList(
        items=[
            _analysis_schema(item) for item in batch_store.list_asset_analyses(state.id)
        ]
    )


def _owned_image(state: SessionState, asset_id: str) -> None:
    if store.asset(state, asset_id) is None:
        raise HTTPException(status_code=404, detail="Image not found in this session.")


def _query_run(state: SessionState, asset_id: str, run_id: str | None):
    if run_id:
        run = batch_store.get_detection_run(
            run_id, scope="query", asset_id=asset_id, session_id=state.id
        )
        if run is None:
            raise HTTPException(
                status_code=404, detail="Detection run not found for this image."
            )
        return run
    run = batch_store.latest_detection_run(
        scope="query", asset_id=asset_id, session_id=state.id
    )
    if run is None:
        raise HTTPException(
            status_code=404, detail="No detection evidence for this image yet."
        )
    return run


def _query_evidence(state: SessionState, asset_id: str, run_id: str | None):
    _owned_image(state, asset_id)
    run = _query_run(state, asset_id, run_id)
    latest = batch_store.latest_detection_run(
        scope="query", asset_id=asset_id, session_id=state.id
    )
    objects = batch_store.list_detection_objects(run)
    return _evidence_schema(run, objects, latest_id=latest.id if latest else None)


@router.get(
    "/{session_id}/assets/{asset_id}/detections",
    response_model=DetectionEvidenceResponse,
    include_in_schema=False,
)
@router.get(
    "/{session_id}/images/{asset_id}/detections",
    response_model=DetectionEvidenceResponse,
)
async def get_image_detections(
    session_id: str,
    asset_id: str,
    run_id: str | None = Query(None),
) -> DetectionEvidenceResponse:
    return _query_evidence(_require(session_id), asset_id, run_id)


@router.get(
    "/{session_id}/assets/{asset_id}/detection-runs",
    response_model=DetectionRunListResponse,
    include_in_schema=False,
)
@router.get(
    "/{session_id}/images/{asset_id}/detection-runs",
    response_model=DetectionRunListResponse,
)
async def list_image_detection_runs(
    session_id: str,
    asset_id: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> DetectionRunListResponse:
    state = _require(session_id)
    _owned_image(state, asset_id)
    runs, total = batch_store.list_detection_runs(
        scope="query",
        asset_id=asset_id,
        session_id=state.id,
        limit=limit,
        offset=offset,
    )
    latest = batch_store.latest_detection_run(
        scope="query", asset_id=asset_id, session_id=state.id
    )
    return DetectionRunListResponse(
        scope="query",
        session_id=state.id,
        asset_id=asset_id,
        latest_run_id=latest.id if latest else None,
        total=total,
        items=[run_summary(run, latest_id=latest.id if latest else None) for run in runs],
    )


@router.get(
    "/{session_id}/assets/{asset_id}/detection-runs/{run_id}",
    response_model=DetectionEvidenceResponse,
    include_in_schema=False,
)
@router.get(
    "/{session_id}/images/{asset_id}/detection-runs/{run_id}",
    response_model=DetectionEvidenceResponse,
)
async def get_image_detection_run(
    session_id: str, asset_id: str, run_id: str
) -> DetectionEvidenceResponse:
    return _query_evidence(_require(session_id), asset_id, run_id)


@router.delete("/{session_id}/analyses/{asset_id}", status_code=204)
async def delete_analysis(session_id: str, asset_id: str) -> Response:
    state = _require(session_id)
    batch_store.delete_asset_analysis(state.id, asset_id)
    batch_store.clear_evidence(asset_id=asset_id)
    batch_store.delete_detection_runs(
        scope="query", session_id=state.id, asset_id=asset_id
    )
    return Response(status_code=204)


@router.delete("/{session_id}/images/{asset_id}", status_code=204)
async def delete_image(session_id: str, asset_id: str) -> Response:
    state = _require(session_id)
    if not store.remove_asset(state, asset_id):
        raise HTTPException(status_code=404, detail="Image not found in this session.")
    batch_store.delete_asset_analysis(state.id, asset_id)
    batch_store.clear_evidence(asset_id=asset_id)
    batch_store.delete_detection_runs(
        scope="query", session_id=state.id, asset_id=asset_id
    )
    return Response(status_code=204)


@router.delete("/{session_id}", status_code=204)
async def delete_session(session_id: str) -> Response:
    state = _require(session_id)
    for asset in state.assets:
        batch_store.clear_evidence(asset_id=asset.id)
    batch_store.delete_asset_analyses(session_id)
    batch_store.delete_detection_runs(scope="query", session_id=session_id)
    store.delete(session_id)
    return Response(status_code=204)
