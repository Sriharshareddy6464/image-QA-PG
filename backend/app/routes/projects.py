import json

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse

from app.config import PROJECT_DIR
from app.schemas.project_schema import (
    ProjectDetail,
    ProjectFile,
    ProjectListItem,
    ProjectListResponse,
    ProjectMessage,
    ProjectMessageExchange,
    ProjectMessageRequest,
)
from app.services import project_chat
from app.services.documents import extract_document, sanitize_filename, validate_document
from app.services.projects import (
    ProjectFileRecord,
    ProjectMessageRecord,
    ProjectState,
    ProjectStore,
)
from app.services.vision import VisionError, VisionNotConfiguredError

router = APIRouter(prefix="/api/projects", tags=["projects"])
store = ProjectStore(PROJECT_DIR)


def _require(project_id: str) -> ProjectState:
    state = store.get(project_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return state


def _file_schema(record: ProjectFileRecord) -> ProjectFile:
    meta = None
    if record.extracted_meta:
        try:
            meta = json.loads(record.extracted_meta)
        except json.JSONDecodeError:
            meta = None
    return ProjectFile(
        id=record.id,
        category=record.category,
        original_filename=record.original_filename,
        mime_type=record.mime_type,
        size_bytes=record.size_bytes,
        uploaded_at=record.uploaded_at,
        processing_status=record.processing_status,
        error=record.error,
        extracted_chars=len(record.extracted_text or ""),
        document_meta=meta,
    )


def _message_schema(record: ProjectMessageRecord) -> ProjectMessage:
    return ProjectMessage(
        id=record.id,
        role=record.role,
        text=record.text,
        created_at=record.created_at,
    )


def _detail(state: ProjectState) -> ProjectDetail:
    return ProjectDetail(
        project_id=state.id,
        title=state.title(),
        created_at=state.created_at,
        updated_at=state.updated_at,
        files=[_file_schema(item) for item in state.files],
        messages=[_message_schema(item) for item in state.messages],
    )


@router.get("", response_model=ProjectListResponse)
async def list_projects(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> ProjectListResponse:
    listings, total = store.list_summaries(limit, offset)
    return ProjectListResponse(
        items=[
            ProjectListItem(
                project_id=item.id,
                title=item.title,
                created_at=item.created_at,
                updated_at=item.updated_at,
                file_count=item.file_count,
                ready_file_count=item.ready_file_count,
                message_count=item.message_count,
                latest_message=item.latest_message,
            )
            for item in listings
        ],
        total=total,
    )


@router.post("", response_model=ProjectDetail, status_code=201)
async def create_project() -> ProjectDetail:
    return _detail(store.create())


@router.get("/{project_id}", response_model=ProjectDetail)
async def get_project(project_id: str) -> ProjectDetail:
    return _detail(_require(project_id))


@router.delete("/{project_id}", status_code=204)
async def delete_project(project_id: str) -> Response:
    _require(project_id)
    store.delete(project_id)
    return Response(status_code=204)


@router.post("/{project_id}/files", response_model=ProjectFile, status_code=201)
async def upload_file(
    project_id: str,
    category: str = Form(...),
    file: UploadFile = File(...),
    replaces: str | None = Form(None),
) -> ProjectFile:
    state = _require(project_id)
    data, ext, mime_type = await validate_document(category, file)
    extraction = extract_document(ext, data)
    filename = sanitize_filename(file.filename, category, ext)

    if replaces and store.file(state, replaces) is None:
        raise HTTPException(status_code=400, detail="replaces: unknown file for this project.")

    try:
        record = store.add_file(
            state,
            category=category,
            original_filename=filename,
            ext=ext,
            mime_type=mime_type,
            data=data,
            processing_status=extraction["status"],
            extracted_text=extraction["text"],
            extracted_meta=extraction["meta"],
            error=extraction["error"],
            replaces=replaces,
        )
    except KeyError:
        raise HTTPException(status_code=400, detail="replaces: unknown file for this project.")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _file_schema(record)


@router.get("/{project_id}/files", response_model=list[ProjectFile])
async def list_files(project_id: str) -> list[ProjectFile]:
    return [_file_schema(item) for item in _require(project_id).files]


@router.get("/{project_id}/files/{file_id}")
async def download_file(project_id: str, file_id: str) -> FileResponse:
    state = _require(project_id)
    record = store.file(state, file_id)
    if record is None:
        raise HTTPException(status_code=404, detail="File not found in this project.")
    path = store.file_path(record)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Stored file is missing on disk.")
    return FileResponse(path, media_type=record.mime_type, filename=record.original_filename)


@router.delete("/{project_id}/files/{file_id}", status_code=204)
async def delete_file(project_id: str, file_id: str) -> Response:
    state = _require(project_id)
    if not store.remove_file(state, file_id):
        raise HTTPException(status_code=404, detail="File not found in this project.")
    return Response(status_code=204)


@router.get("/{project_id}/history", response_model=list[ProjectMessage])
async def get_history(project_id: str) -> list[ProjectMessage]:
    return [_message_schema(item) for item in _require(project_id).messages]


@router.post("/{project_id}/messages", response_model=ProjectMessageExchange)
async def post_message(project_id: str, payload: ProjectMessageRequest) -> ProjectMessageExchange:
    state = _require(project_id)
    message = payload.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="message: must not be blank.")
    try:
        exchange = await project_chat.reply(store, state, message)
    except VisionNotConfiguredError:
        raise HTTPException(
            status_code=503,
            detail="AI provider is not configured. Add GEMINI_API_KEY to backend/.env.",
        )
    except VisionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))
    return exchange
