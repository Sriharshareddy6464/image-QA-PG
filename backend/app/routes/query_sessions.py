from fastapi import APIRouter, File, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse

from app.config import QUERY_SESSION_DIR
from app.schemas.query_session_schema import (
    QueryPlan,
    QueryPlanSceneUpdate,
    QueryPlanShotUpdate,
    QuerySession,
    QuerySessionCreate,
    QuerySessionFile,
    QuerySessionList,
    QuerySessionListItem,
    QuerySessionRename,
    QuerySessionUploadResult,
    QuerySheetAdded,
    QuerySheetsUploadResult,
)
from app.services import query_plan as plan_service
from app.services.query_sessions import (
    QuerySessionFileRecord,
    QuerySessionRecord,
    QuerySessionStore,
    file_url,
    validate_query_image,
    validate_query_sheet,
)

router = APIRouter(prefix="/api/query-sessions", tags=["query-sessions"])
store = QuerySessionStore(QUERY_SESSION_DIR)


def _file_schema(record: QuerySessionFileRecord) -> QuerySessionFile:
    return QuerySessionFile(
        id=record.id,
        name=record.name,
        kind=record.kind,
        size_bytes=record.size_bytes,
        mime_type=record.mime_type,
        created_at=record.created_at,
        url=file_url(record.query_session_id, record.id),
    )


def _session_schema(record: QuerySessionRecord) -> QuerySession:
    return QuerySession(
        id=record.id,
        title=record.title,
        created_at=record.created_at,
        updated_at=record.updated_at,
        master_shots=[_file_schema(item) for item in record.master_shots],
        shot_sheet=_file_schema(record.shot_sheet) if record.shot_sheet else None,
        master_sheet=_file_schema(record.master_sheet) if record.master_sheet else None,
        shots=[_file_schema(item) for item in record.shots],
    )


def _require(session_id: str) -> QuerySessionRecord:
    record = store.get(session_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Query session not found.")
    return record


@router.get("", response_model=QuerySessionList)
async def list_query_sessions(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> QuerySessionList:
    items, total = store.list_summaries(limit, offset)
    return QuerySessionList(
        items=[
            QuerySessionListItem(
                id=item.id,
                title=item.title,
                created_at=item.created_at,
                updated_at=item.updated_at,
                master_count=item.master_count,
                shot_count=item.shot_count,
            )
            for item in items
        ],
        total=total,
    )


@router.post("", response_model=QuerySession, status_code=201)
async def create_query_session(payload: QuerySessionCreate = QuerySessionCreate()) -> QuerySession:
    try:
        return _session_schema(store.create(payload.title))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/{session_id}", response_model=QuerySession)
async def get_query_session(session_id: str) -> QuerySession:
    return _session_schema(_require(session_id))


@router.patch("/{session_id}", response_model=QuerySession)
async def rename_query_session(session_id: str, payload: QuerySessionRename) -> QuerySession:
    try:
        record = store.rename(session_id, payload.title)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Query session not found.")
    return _session_schema(record)


@router.delete("/{session_id}", status_code=204)
async def delete_query_session(session_id: str) -> Response:
    if not store.delete(session_id):
        raise HTTPException(status_code=404, detail="Query session not found.")
    return Response(status_code=204)


@router.post("/{session_id}/master-shots", response_model=QuerySessionUploadResult)
async def upload_master_shots(
    session_id: str,
    files: list[UploadFile] = File(...),
) -> QuerySessionUploadResult:
    _require(session_id)
    added: list[QuerySessionFile] = []
    rejected: list[dict[str, str]] = []
    for upload in files:
        name = upload.filename or "upload"
        try:
            data, ext, mime_type, clean = await validate_query_image(upload)
            record = store.add_file(
                session_id,
                name=clean,
                kind="master",
                ext=ext,
                mime_type=mime_type,
                data=data,
            )
            added.append(_file_schema(record))
        except ValueError as exc:
            rejected.append({"name": name, "reason": str(exc)})
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Query session not found.") from exc
    return QuerySessionUploadResult(
        session=_session_schema(_require(session_id)), added=added, rejected=rejected
    )


@router.post("/{session_id}/shots", response_model=QuerySessionUploadResult)
async def upload_shots(
    session_id: str,
    files: list[UploadFile] = File(...),
) -> QuerySessionUploadResult:
    _require(session_id)
    added: list[QuerySessionFile] = []
    rejected: list[dict[str, str]] = []
    for upload in files:
        name = upload.filename or "upload"
        try:
            data, ext, mime_type, clean = await validate_query_image(upload)
            record = store.add_file(
                session_id,
                name=clean,
                kind="shot",
                ext=ext,
                mime_type=mime_type,
                data=data,
            )
            added.append(_file_schema(record))
        except ValueError as exc:
            rejected.append({"name": name, "reason": str(exc)})
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Query session not found.") from exc
    return QuerySessionUploadResult(
        session=_session_schema(_require(session_id)), added=added, rejected=rejected
    )


@router.put("/{session_id}/shot-sheet", response_model=QuerySession)
async def replace_shot_sheet(session_id: str, file: UploadFile = File(...)) -> QuerySession:
    _require(session_id)
    try:
        data, ext, mime_type, name = await validate_query_sheet(file)
        parsed_production = None
        if ext in {".xlsx", ".csv"}:
            try:
                parsed = plan_service.parse_query_sheet_bytes(name, data)
            except plan_service.DialogueSheetError as exc:
                raise HTTPException(status_code=415, detail=str(exc)) from exc
            except plan_service.UnsupportedSheetError:
                parsed = None
            if parsed is not None:
                if parsed["type"] == "master":
                    raise HTTPException(
                        status_code=415,
                        detail="This is a master shot sheet. Upload it with POST /sheets instead.",
                    )
                if parsed["type"] == "production":
                    parsed_production = parsed
        record = store.add_file(
            session_id,
            name=name,
            kind="sheet",
            ext=ext,
            mime_type=mime_type,
            data=data,
        )
        if parsed_production is not None:
            plan_service.store.apply_sheet_upload(session_id, parsed_production)
        else:
            store.clear_production_plan(session_id)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Query session not found.") from exc
    updated = store.get(record.query_session_id)
    assert updated is not None
    return _session_schema(updated)


@router.post("/{session_id}/sheets", response_model=QuerySheetsUploadResult)
async def upload_query_sheets(
    session_id: str,
    files: list[UploadFile] = File(...),
) -> QuerySheetsUploadResult:
    _require(session_id)
    added: list[QuerySheetAdded] = []
    rejected: list[dict[str, str]] = []
    for upload in files:
        raw_name = upload.filename or "upload"
        try:
            data, ext, mime_type, clean = await validate_query_sheet(upload)
            parsed = plan_service.parse_query_sheet_bytes(clean, data)
            sheet_type = parsed["type"]
            file_kind = "master_sheet" if sheet_type == "master" else "sheet"
            record = store.add_file(
                session_id,
                name=clean,
                kind=file_kind,
                ext=ext,
                mime_type=mime_type,
                data=data,
            )
            plan_service.store.apply_sheet_upload(session_id, parsed)
            added.append(QuerySheetAdded(file=_file_schema(record), type=sheet_type))
        except ValueError as exc:
            rejected.append({"name": raw_name, "reason": str(exc)})
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Query session not found.") from exc
    return QuerySheetsUploadResult(
        session=_session_schema(_require(session_id)),
        added=added,
        rejected=rejected,
    )


@router.get("/{session_id}/plan", response_model=QueryPlan)
async def get_query_plan(session_id: str) -> QueryPlan:
    _require(session_id)
    try:
        return QueryPlan(**plan_service.store.get_plan(session_id))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Query session not found.") from exc


@router.patch("/{session_id}/plan/scenes/{scene}", response_model=QueryPlan)
async def link_plan_scene_master(
    session_id: str,
    scene: int,
    payload: QueryPlanSceneUpdate,
) -> QueryPlan:
    _require(session_id)
    try:
        return QueryPlan(**plan_service.store.set_scene_master(session_id, scene, payload.master_id))
    except KeyError as exc:
        label = str(exc.args[0]) if exc.args else "scene"
        if label == "session":
            raise HTTPException(status_code=404, detail="Query session not found.") from exc
        raise HTTPException(status_code=404, detail="Scene not found in the master sheet.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.patch("/{session_id}/plan/shots/{number}", response_model=QueryPlan)
async def link_plan_shot_file(
    session_id: str,
    number: int,
    payload: QueryPlanShotUpdate,
) -> QueryPlan:
    _require(session_id)
    try:
        return QueryPlan(**plan_service.store.set_shot_file(session_id, number, payload.file_id))
    except KeyError as exc:
        label = str(exc.args[0]) if exc.args else "shot"
        if label == "session":
            raise HTTPException(status_code=404, detail="Query session not found.") from exc
        raise HTTPException(status_code=404, detail="Shot not found in the production sheet.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("/{session_id}/files/{file_id}", response_model=QuerySession)
async def delete_query_session_file(session_id: str, file_id: str) -> QuerySession:
    _require(session_id)
    if not store.remove_file(session_id, file_id):
        raise HTTPException(status_code=404, detail="File not found in this query session.")
    return _session_schema(_require(session_id))


@router.get("/{session_id}/files/{file_id}")
async def get_query_session_file(session_id: str, file_id: str) -> FileResponse:
    _require(session_id)
    record = store.file(session_id, file_id)
    if record is None:
        raise HTTPException(status_code=404, detail="File not found in this query session.")
    path = store.file_path(record)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Stored file is missing on disk.")
    return FileResponse(path, media_type=record.mime_type, filename=record.name)
