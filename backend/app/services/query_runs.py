import json
import os
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.config import (
    CV_IMAGE_MAX_DIMENSION,
    DATABASE_URL,
    QUERY_MAX_IMAGE_BYTES,
    QUERY_SESSION_DIR,
)
from app.models import QueryRunResultRow, QueryRunRow, QuerySessionFileRow, QuerySessionRow
from app.services import database
from app.services.cv import detector, preprocess
from app.services.query_sessions import QuerySessionStore

RESTART_ERROR = "Stopped by a restart. Start the check again."


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat()


def _parse(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


@dataclass(frozen=True)
class QueryRunResultRecord:
    file_id: str
    status: str
    error: str | None
    width: int | None
    height: int | None
    detections: list[dict]
    master_id: str | None
    sort_status: str | None
    sort_reason: str | None
    reason: str | None


@dataclass(frozen=True)
class QueryRunRecord:
    id: str
    session_id: str
    note: str | None
    status: str
    total: int
    done: int
    error: str | None
    created_at: datetime
    finished_at: datetime | None
    results: list[QueryRunResultRecord]


class ActiveQueryRunError(ValueError):
    pass


class QueryRunStore:
    def __init__(self, db_path: Path | None = None):
        self.db_path = Path(db_path) if db_path else Path(QUERY_SESSION_DIR).parent / "imgqa.db"
        if db_path:
            self._url = database.sqlite_url(self.db_path)
        elif os.getenv("DATABASE_URL", "").strip():
            self._url = DATABASE_URL
        else:
            self._url = database.sqlite_url(self.db_path)
        self._factory = database.make_session_factory(self._url)
        self._lock = threading.Lock()

    def close(self) -> None:
        database.get_engine(self._url).dispose()

    @staticmethod
    def _result_record(row: QueryRunResultRow) -> QueryRunResultRecord:
        try:
            detections = json.loads(row.detections_json or "[]")
        except (TypeError, json.JSONDecodeError):
            detections = []
        return QueryRunResultRecord(
            file_id=row.file_id,
            status=row.status,
            error=row.error,
            width=row.width,
            height=row.height,
            detections=detections if isinstance(detections, list) else [],
            master_id=row.master_id,
            sort_status=row.sort_status,
            sort_reason=row.sort_reason,
            reason=row.reason,
        )

    def _record(self, session, row: QueryRunRow) -> QueryRunRecord:
        result_rows = session.scalars(
            select(QueryRunResultRow)
            .where(QueryRunResultRow.run_id == row.id)
            .order_by(QueryRunResultRow.seq)
        ).all()
        return QueryRunRecord(
            id=row.id,
            session_id=row.session_id,
            note=row.note,
            status=row.status,
            total=row.total,
            done=row.done,
            error=row.error,
            created_at=datetime.fromisoformat(row.created_at),
            finished_at=_parse(row.finished_at),
            results=[self._result_record(item) for item in result_rows],
        )

    def create(self, session_id: str, note: str | None) -> QueryRunRecord:
        run_id = uuid.uuid4().hex
        now = _iso(_now())
        try:
            with self._lock, self._factory.begin() as session:
                if session.get(QuerySessionRow, session_id) is None:
                    raise KeyError(session_id)
                active_id = session.scalar(
                    select(QueryRunRow.id).where(
                        QueryRunRow.session_id == session_id,
                        QueryRunRow.status.in_(("queued", "running")),
                    )
                )
                if active_id is not None:
                    raise ActiveQueryRunError("A query run is already active for this session.")
                shots = session.scalars(
                    select(QuerySessionFileRow)
                    .where(
                        QuerySessionFileRow.query_session_id == session_id,
                        QuerySessionFileRow.kind == "shot",
                    )
                    .order_by(QuerySessionFileRow.seq)
                ).all()
                if not shots:
                    raise ValueError("Add at least one shot before starting a check.")
                row = QueryRunRow(
                    id=run_id,
                    session_id=session_id,
                    note=note,
                    status="queued",
                    total=len(shots),
                    done=0,
                    created_at=now,
                )
                session.add(row)
                session.flush()
                session.add_all(
                    QueryRunResultRow(run_id=run_id, file_id=shot.id, status="waiting", detections_json="[]")
                    for shot in shots
                )
        except IntegrityError as exc:
            raise ActiveQueryRunError("A query run is already active for this session.") from exc
        result = self.get(run_id)
        if result is None:
            raise RuntimeError("The new query run could not be read after commit.")
        return result

    def get(self, run_id: str) -> QueryRunRecord | None:
        with self._factory() as session:
            row = session.scalar(select(QueryRunRow).where(QueryRunRow.id == run_id))
            return self._record(session, row) if row is not None else None

    def latest(self, session_id: str) -> QueryRunRecord | None:
        with self._factory() as session:
            row = session.scalar(
                select(QueryRunRow)
                .where(QueryRunRow.session_id == session_id)
                .order_by(QueryRunRow.created_at.desc(), QueryRunRow.seq.desc())
                .limit(1)
            )
            return self._record(session, row) if row is not None else None

    def mark_running(self, run_id: str) -> bool:
        with self._lock, self._factory.begin() as session:
            row = session.scalar(select(QueryRunRow).where(QueryRunRow.id == run_id))
            if row is None or row.status != "queued":
                return False
            row.status = "running"
            return True

    def save_result(
        self,
        run_id: str,
        file_id: str,
        *,
        status: str,
        error: str | None = None,
        width: int | None = None,
        height: int | None = None,
        detections: list[dict] | None = None,
        master_id: str | None = None,
        sort_status: str | None = None,
        sort_reason: str | None = None,
        reason: str | None = None,
    ) -> bool:
        with self._lock, self._factory.begin() as session:
            run = session.scalar(select(QueryRunRow).where(QueryRunRow.id == run_id))
            if run is None or run.status != "running":
                return False
            result = session.scalar(
                select(QueryRunResultRow).where(
                    QueryRunResultRow.run_id == run_id,
                    QueryRunResultRow.file_id == file_id,
                )
            )
            if result is None or result.status != "waiting":
                return False
            result.status = status
            result.error = error
            result.width = width
            result.height = height
            result.detections_json = json.dumps(detections or [], separators=(",", ":"))
            result.master_id = master_id
            result.sort_status = sort_status
            result.sort_reason = sort_reason
            if reason is not None:
                result.reason = reason
            run.done += 1
            return True

    def finish(self, run_id: str) -> bool:
        with self._lock, self._factory.begin() as session:
            row = session.scalar(select(QueryRunRow).where(QueryRunRow.id == run_id))
            if row is None or row.status != "running":
                return False
            row.status = "done"
            row.finished_at = _iso(_now())
            return True

    def fail(self, run_id: str, error: str) -> bool:
        now = _iso(_now())
        with self._lock, self._factory.begin() as session:
            row = session.scalar(select(QueryRunRow).where(QueryRunRow.id == run_id))
            if row is None or row.status not in {"queued", "running"}:
                return False
            session.execute(
                update(QueryRunResultRow)
                .where(
                    QueryRunResultRow.run_id == run_id,
                    QueryRunResultRow.status == "waiting",
                )
                .values(status="failed", error=error)
            )
            row.status = "failed"
            row.done = row.total
            row.error = error
            row.finished_at = now
            return True

    def recover_interrupted_runs(self) -> int:
        """Fail unfinished rows from the prior process at application startup.

        This recovery policy assumes a single API process: with multiple
        processes, one process could mistake another process's active run for
        an interrupted run.
        """
        now = _iso(_now())
        with self._lock, self._factory.begin() as session:
            rows = session.scalars(
                select(QueryRunRow).where(QueryRunRow.status.in_(("queued", "running")))
            ).all()
            ids = [row.id for row in rows]
            if not ids:
                return 0
            session.execute(
                update(QueryRunResultRow)
                .where(
                    QueryRunResultRow.run_id.in_(ids),
                    QueryRunResultRow.status == "waiting",
                )
                .values(status="failed", error=RESTART_ERROR)
            )
            for row in rows:
                row.status = "failed"
                row.done = row.total
                row.error = RESTART_ERROR
                row.finished_at = now
            return len(rows)


store = QueryRunStore()
session_store = QuerySessionStore(QUERY_SESSION_DIR)


def _clamp(value: float) -> float:
    return min(1.0, max(0.0, float(value)))


def _detections(raw_detections: list[dict]) -> list[dict]:
    output: list[dict] = []
    for item in raw_detections:
        box = item.get("bbox_normalized") or item.get("bbox") or {}
        if not isinstance(box, dict):
            continue
        try:
            x1 = _clamp(box.get("x_min", box.get("x1")))
            y1 = _clamp(box.get("y_min", box.get("y1")))
            x2 = max(x1, _clamp(box.get("x_max", box.get("x2"))))
            y2 = max(y1, _clamp(box.get("y_max", box.get("y2"))))
            score = _clamp(item.get("confidence", item.get("score")))
        except (TypeError, ValueError):
            continue
        output.append(
            {
                "label": str(item.get("class") or item.get("label") or "object"),
                "score": score,
                "box": [x1, y1, x2 - x1, y2 - y1],
            }
        )
    return output


def _sort_status(value: str) -> str | None:
    if value == "matched":
        return "sorted"
    return value if value in {"unsure", "no_match"} else None


def execute_run(run_id: str) -> None:
    """Run one local YOLOX pass off the request thread and persist each result."""
    run = store.get(run_id)
    if run is None or not store.mark_running(run_id):
        return
    try:
        ready = detector.readiness()
    except Exception as exc:
        store.fail(run_id, f"YOLOX detector unavailable: readiness check failed ({type(exc).__name__}).")
        return
    if not ready.get("ready"):
        detail = str(ready.get("error") or "YOLOX model readiness check failed.")
        store.fail(run_id, f"YOLOX detector unavailable: {detail}")
        return

    from app.services.matching.master_sort import prepare_master_features, sort_shot_with_master_features

    query_session = session_store.get(run.session_id)
    master_features = None
    if query_session is not None and query_session.master_shots:
        try:
            master_features = prepare_master_features([
                {"master_id": master.id, "image": session_store.file_path(master).read_bytes()}
                for master in query_session.master_shots
            ])
        except Exception as exc:
            master_features = {"decoded": [], "valid_masters": [], "master_errors": [
                {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
            ]}

    for initial_result in run.results:
        current = store.get(run_id)
        if current is None or current.status != "running":
            return
        file_record = session_store.file(run.session_id, initial_result.file_id)
        if file_record is None:
            store.save_result(
                run_id,
                initial_result.file_id,
                status="failed",
                error="Image file was deleted while this check was running.",
                sort_reason="Image file was deleted while this check was running." if master_features is not None else None,
            )
            continue
        try:
            data = session_store.file_path(file_record).read_bytes()
            prepared = preprocess.prepare(
                data,
                max_dimension=CV_IMAGE_MAX_DIMENSION,
                max_bytes=QUERY_MAX_IMAGE_BYTES,
            )
            if prepared.status != "ok" or prepared.image is None:
                sort_result = sort_shot_with_master_features(master_features, data, file_record.id) if master_features is not None else None
                store.save_result(
                    run_id,
                    initial_result.file_id,
                    status="failed",
                    error=prepared.error or "Image could not be decoded.",
                    sort_status=_sort_status(sort_result["status"]) if sort_result else None,
                    master_id=sort_result["master_id"] if sort_result else None,
                    sort_reason=sort_result["reason"] if sort_result else None,
                )
                continue
            geometry = prepared.geometry()
            detected = detector.detect(prepared.image, geometry=geometry)
            sort_result = sort_shot_with_master_features(master_features, data, file_record.id) if master_features is not None else None
            if detected.get("status") in {"unavailable", "disabled"}:
                reason = detected.get("error") or "YOLOX detector became unavailable."
                store.fail(run_id, f"YOLOX detector unavailable: {reason}")
                return
            if detected.get("status") != "ok":
                store.save_result(
                    run_id,
                    initial_result.file_id,
                    status="failed",
                    error=detected.get("error") or "YOLOX detection failed for this image.",
                    width=geometry["width"],
                    height=geometry["height"],
                    master_id=sort_result["master_id"] if sort_result else None,
                    sort_status=_sort_status(sort_result["status"]) if sort_result else None,
                    sort_reason=sort_result["reason"] if sort_result else None,
                )
                continue
            store.save_result(
                run_id,
                initial_result.file_id,
                status="done",
                width=geometry["width"],
                height=geometry["height"],
                detections=_detections(detected.get("detections") or []),
                master_id=sort_result["master_id"] if sort_result else None,
                sort_status=_sort_status(sort_result["status"]) if sort_result else None,
                sort_reason=sort_result["reason"] if sort_result else None,
            )
        except Exception as exc:
            store.save_result(
                run_id,
                initial_result.file_id,
                status="failed",
                error=f"{type(exc).__name__}: {str(exc)[:240]}",
            )
    store.finish(run_id)
