from fastapi import APIRouter, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse

from app.schemas.query_redo_schema import (
    QueryRedoNextCreate,
    QueryRedoPrompt,
    QueryRedoPromptCreate,
    QueryRedoPromptList,
    QueryRedoPromptUpdate,
    QueryRedoTake,
    QueryRedoTakeRejected,
    QueryRedoTakeUpdate,
    QueryRedoTakeUploadResult,
    QueryRedoVersion,
)
from app.schemas.query_run_schema import QueryRunDetection
from app.services import query_redo as redo_service
from app.services.query_sessions import validate_query_image
from app.services.queue import queue

router = APIRouter(prefix="/api/query-sessions", tags=["query-redo"])


def _take_schema(record: redo_service.QueryRedoTakeRecord) -> QueryRedoTake:
    return QueryRedoTake(
        take=record.take,
        id=record.id,
        name=record.name,
        size_bytes=record.size_bytes,
        mime_type=record.mime_type,
        created_at=record.created_at,
        url=redo_service.take_url(record.session_id, record.prompt_id, record.id),
        check_status=record.check_status,
        error=record.error,
        width=record.width,
        height=record.height,
        detections=[QueryRunDetection(**det) for det in record.detections],
        master_id=record.master_id,
        sort_status=record.sort_status,
        sort_reason=record.sort_reason,
        verdict=record.verdict,
        reason=record.reason,
    )


def _prompt_schema(record: redo_service.QueryRedoPromptRecord) -> QueryRedoPrompt:
    return QueryRedoPrompt(
        id=record.id,
        code=record.code,
        mode=record.mode,
        file_ids=record.file_ids,
        master_id=record.master_id,
        text=record.text,
        versions=[
            QueryRedoVersion(
                for_take=v.for_take,
                text=v.text,
                created_at=v.created_at,
            )
            for v in record.versions
        ],
        created_at=record.created_at,
        updated_at=record.updated_at,
        takes=[_take_schema(item) for item in record.takes],
    )


@router.get("/{session_id}/redo-prompts", response_model=QueryRedoPromptList)
async def list_redo_prompts(session_id: str) -> QueryRedoPromptList:
    try:
        items = redo_service.store.list_prompts(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Query session not found.") from exc
    return QueryRedoPromptList(items=[_prompt_schema(item) for item in items])


@router.post("/{session_id}/redo-prompts", response_model=QueryRedoPromptList, status_code=201)
async def create_redo_prompts(
    session_id: str,
    payload: QueryRedoPromptCreate,
) -> QueryRedoPromptList:
    try:
        items = redo_service.store.create_prompts(
            session_id,
            mode=payload.mode,
            file_ids=payload.file_ids,
            instruction=payload.instruction,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Query session not found.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return QueryRedoPromptList(items=[_prompt_schema(item) for item in items])


@router.patch("/{session_id}/redo-prompts/{prompt_id}", response_model=QueryRedoPrompt)
async def update_redo_prompt(
    session_id: str,
    prompt_id: str,
    payload: QueryRedoPromptUpdate,
) -> QueryRedoPrompt:
    try:
        record = redo_service.store.update_prompt_text(session_id, prompt_id, payload.text)
    except redo_service.RedoConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Redo prompt not found.")
    return _prompt_schema(record)


@router.delete("/{session_id}/redo-prompts/{prompt_id}", status_code=204)
async def delete_redo_prompt(session_id: str, prompt_id: str) -> Response:
    if not redo_service.store.delete_prompt(session_id, prompt_id):
        raise HTTPException(status_code=404, detail="Redo prompt not found.")
    return Response(status_code=204)


@router.post(
    "/{session_id}/redo-prompts/{prompt_id}/recheck",
    response_model=QueryRedoPrompt,
    status_code=202,
)
async def recheck_redo_prompt(session_id: str, prompt_id: str) -> QueryRedoPrompt:
    try:
        record = redo_service.store.start_recheck(session_id, prompt_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Redo prompt not found.") from exc
    except redo_service.RedoConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    response = _prompt_schema(record)
    try:
        queue.enqueue(f"query-recheck:{record.id}")
    except Exception as exc:
        redo_service.store.fail_waiting_takes(record.id, "The recheck could not be queued.")
        raise HTTPException(status_code=503, detail="The recheck could not be queued.") from exc
    return response


@router.post(
    "/{session_id}/redo-prompts/{prompt_id}/next",
    response_model=QueryRedoPrompt,
)
async def create_next_redo_prompt(
    session_id: str,
    prompt_id: str,
    payload: QueryRedoNextCreate = QueryRedoNextCreate(),
) -> QueryRedoPrompt:
    try:
        record = redo_service.store.create_next_version(
            session_id,
            prompt_id,
            instruction=payload.instruction,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Redo prompt not found.") from exc
    except redo_service.RedoConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _prompt_schema(record)


@router.post(
    "/{session_id}/redo-prompts/{prompt_id}/takes",
    response_model=QueryRedoTakeUploadResult,
)
async def upload_redo_takes(
    session_id: str,
    prompt_id: str,
    files: list[UploadFile] = File(...),
) -> QueryRedoTakeUploadResult:
    if redo_service.store.get_prompt(session_id, prompt_id) is None:
        raise HTTPException(status_code=404, detail="Redo prompt not found.")
    added: list[QueryRedoTake] = []
    rejected: list[QueryRedoTakeRejected] = []
    for upload in files:
        name = upload.filename or "upload"
        try:
            data, ext, mime_type, clean = await validate_query_image(upload)
            record = redo_service.store.add_take(
                session_id,
                prompt_id,
                name=clean,
                ext=ext,
                mime_type=mime_type,
                data=data,
            )
            added.append(_take_schema(record))
        except ValueError as exc:
            rejected.append(QueryRedoTakeRejected(name=name, reason=str(exc)))
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Redo prompt not found.") from exc
    updated = redo_service.store.get_prompt(session_id, prompt_id)
    if updated is None:
        raise HTTPException(status_code=404, detail="Redo prompt not found.")
    return QueryRedoTakeUploadResult(
        prompt=_prompt_schema(updated),
        added=added,
        rejected=rejected,
    )


@router.patch(
    "/{session_id}/redo-prompts/{prompt_id}/takes/{take_id}",
    response_model=QueryRedoPrompt,
)
async def update_redo_take(
    session_id: str,
    prompt_id: str,
    take_id: str,
    payload: QueryRedoTakeUpdate,
) -> QueryRedoPrompt:
    try:
        record = redo_service.store.update_take(
            session_id,
            prompt_id,
            take_id,
            fields_set=set(payload.model_fields_set),
            verdict=payload.verdict,
            reason=payload.reason,
        )
    except KeyError as exc:
        label = str(exc.args[0]) if exc.args else "item"
        if label == "take":
            raise HTTPException(status_code=404, detail="Redo take not found.") from exc
        raise HTTPException(status_code=404, detail="Redo prompt not found.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _prompt_schema(record)


@router.get("/{session_id}/redo-prompts/{prompt_id}/takes/{take_id}")
async def get_redo_take_file(
    session_id: str,
    prompt_id: str,
    take_id: str,
) -> FileResponse:
    record = redo_service.store.get_take(session_id, prompt_id, take_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Redo take not found in this prompt.")
    path = redo_service.store.take_path(record)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Stored redo take is missing on disk.")
    return FileResponse(path, media_type=record.mime_type, filename=record.name)
