from fastapi import APIRouter, HTTPException, Response

from app.schemas.query_run_schema import (
    QueryRun,
    QueryRunCreate,
    QueryRunDetection,
    QueryRunResult,
)
from app.services import query_runs as run_service
from app.services.queue import queue

router = APIRouter(prefix="/api/query-sessions", tags=["query-runs"])


def _schema(record: run_service.QueryRunRecord) -> QueryRun:
    return QueryRun(
        id=record.id,
        session_id=record.session_id,
        note=record.note,
        status=record.status,
        total=record.total,
        done=record.done,
        error=record.error,
        created_at=record.created_at,
        finished_at=record.finished_at,
        results=[
            QueryRunResult(
                file_id=item.file_id,
                status=item.status,
                error=item.error,
                width=item.width,
                height=item.height,
                detections=[QueryRunDetection(**detection) for detection in item.detections],
                master_id=item.master_id,
                sort_status=item.sort_status,
                sort_reason=item.sort_reason,
                not_detected=None,
                verdict=None,
                reason=item.reason,
            )
            for item in record.results
        ],
    )


@router.post("/{session_id}/runs", response_model=QueryRun, status_code=202)
async def start_query_run(session_id: str, payload: QueryRunCreate = QueryRunCreate()) -> QueryRun:
    try:
        record = run_service.store.create(session_id, payload.note)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Query session not found.") from exc
    except run_service.ActiveQueryRunError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    response = _schema(record)
    try:
        queue.enqueue(f"query-run:{record.id}")
    except Exception as exc:
        run_service.store.fail(record.id, "The query run could not be queued.")
        raise HTTPException(status_code=503, detail="The query run could not be queued.") from exc
    return response


@router.get("/{session_id}/runs/latest", response_model=QueryRun)
async def latest_query_run(session_id: str) -> QueryRun:
    record = run_service.store.latest(session_id)
    if record is None:
        raise HTTPException(status_code=404, detail="No query run found.")
    return _schema(record)
