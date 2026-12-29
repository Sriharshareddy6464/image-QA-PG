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
from app.models import (
    QueryPlanSceneRow,
    QueryPlanShotRow,
    QueryRunResultRow,
    QueryRunRow,
    QuerySessionFileRow,
    QuerySessionRow,
)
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
    master_source: str | None
    sorter_hint: dict | None
    expected: dict | None
    people_found: int | None
    verdict: str | None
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
        expected = None
        if row.expected_json:
            try:
                parsed_exp = json.loads(row.expected_json)
                if isinstance(parsed_exp, dict):
                    expected = parsed_exp
            except (TypeError, json.JSONDecodeError):
                expected = None
        sorter_hint = None
        if (
            row.master_source == "sheet"
            and row.auto_sort_status == "sorted"
            and row.auto_master_id
            and row.master_id
            and row.auto_master_id != row.master_id
        ):
            sorter_hint = {"master_id": row.auto_master_id, "status": "sorted"}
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
            master_source=row.master_source,
            sorter_hint=sorter_hint,
            expected=expected,
            people_found=row.people_found,
            verdict=row.verdict,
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
                valid_master_ids = set(
                    session.scalars(
                        select(QuerySessionFileRow.id).where(
                            QuerySessionFileRow.query_session_id == session_id,
                            QuerySessionFileRow.kind == "master",
                        )
                    ).all()
                )
                previous_run = session.scalar(
                    select(QueryRunRow)
                    .where(QueryRunRow.session_id == session_id)
                    .order_by(QueryRunRow.created_at.desc(), QueryRunRow.seq.desc())
                    .limit(1)
                )
                previous_by_file: dict[str, QueryRunResultRow] = {}
                if previous_run is not None:
                    prev_rows = session.scalars(
                        select(QueryRunResultRow).where(
                            QueryRunResultRow.run_id == previous_run.id
                        )
                    ).all()
                    previous_by_file = {item.file_id: item for item in prev_rows}

                plan_shots_by_file: dict[str, QueryPlanShotRow] = {}
                for ps in session.scalars(
                    select(QueryPlanShotRow).where(
                        QueryPlanShotRow.session_id == session_id,
                        QueryPlanShotRow.file_id.is_not(None),
                        QueryPlanShotRow.reuse_of.is_(None),
                    )
                ).all():
                    plan_shots_by_file[ps.file_id] = ps
                scene_master_map: dict[int, str | None] = {
                    sc.scene: (sc.master_id if sc.master_id in valid_master_ids else None)
                    for sc in session.scalars(
                        select(QueryPlanSceneRow).where(QueryPlanSceneRow.session_id == session_id)
                    ).all()
                }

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
                new_results: list[QueryRunResultRow] = []
                for shot in shots:
                    prev = previous_by_file.get(shot.id)
                    carried_user_master = (
                        prev.user_master_id
                        if prev is not None and prev.user_master_id in valid_master_ids
                        else None
                    )
                    plan_shot = plan_shots_by_file.get(shot.id)
                    sheet_master_id = (
                        scene_master_map.get(plan_shot.scene)
                        if plan_shot is not None and plan_shot.scene is not None
                        else None
                    )
                    expected_json = None
                    if plan_shot is not None:
                        try:
                            people_list = json.loads(plan_shot.people_json or "[]")
                        except (TypeError, json.JSONDecodeError):
                            people_list = []
                        if not isinstance(people_list, list):
                            people_list = []
                        is_insert = bool(plan_shot.is_insert)
                        expected_json = json.dumps(
                            {
                                "people": people_list,
                                "count": None if is_insert else len(people_list),
                            },
                            separators=(",", ":"),
                        )
                    if carried_user_master is not None:
                        init_master = carried_user_master
                        init_sort_status = "sorted"
                        init_source = "user"
                    elif sheet_master_id is not None:
                        init_master = sheet_master_id
                        init_sort_status = "sorted"
                        init_source = "sheet"
                    else:
                        init_master = None
                        init_sort_status = None
                        init_source = None
                    new_results.append(
                        QueryRunResultRow(
                            run_id=run_id,
                            file_id=shot.id,
                            status="waiting",
                            detections_json="[]",
                            verdict=prev.verdict if prev is not None else None,
                            reason=prev.reason if prev is not None else None,
                            user_master_id=carried_user_master,
                            sheet_master_id=sheet_master_id,
                            master_source=init_source,
                            expected_json=expected_json,
                            master_id=init_master,
                            sort_status=init_sort_status,
                        )
                    )
                session.add_all(new_results)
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
            det_list = detections or []
            result.detections_json = json.dumps(det_list, separators=(",", ":"))
            result.people_found = (
                sum(
                    1
                    for d in det_list
                    if isinstance(d, dict) and str(d.get("label") or "").strip().lower() == "person"
                )
                if status == "done"
                else None
            )
            result.auto_master_id = master_id
            result.auto_sort_status = sort_status
            result.sort_reason = sort_reason

            def _master_exists(mid: str | None) -> bool:
                if not mid:
                    return False
                return (
                    session.scalar(
                        select(QuerySessionFileRow.id).where(
                            QuerySessionFileRow.query_session_id == run.session_id,
                            QuerySessionFileRow.id == mid,
                            QuerySessionFileRow.kind == "master",
                        )
                    )
                    is not None
                )

            if result.user_master_id is not None and _master_exists(result.user_master_id):
                result.master_id = result.user_master_id
                result.sort_status = "sorted"
                result.master_source = "user"
            else:
                if result.user_master_id is not None:
                    result.user_master_id = None
                if result.sheet_master_id is not None and _master_exists(result.sheet_master_id):
                    result.master_id = result.sheet_master_id
                    result.sort_status = "sorted"
                    result.master_source = "sheet"
                else:
                    if result.sheet_master_id is not None:
                        result.sheet_master_id = None
                    result.master_id = master_id
                    result.sort_status = sort_status
                    result.master_source = "sorter" if (master_id is not None or sort_status is not None) else None
            if reason is not None:
                result.reason = reason
            run.done += 1
            return True

    def update_result(
        self,
        session_id: str,
        file_id: str,
        *,
        fields_set: set[str],
        verdict: str | None = None,
        reason: str | None = None,
        master_id: str | None = None,
    ) -> QueryRunRecord:
        with self._lock, self._factory.begin() as session:
            if session.get(QuerySessionRow, session_id) is None:
                raise KeyError("session")
            run = session.scalar(
                select(QueryRunRow)
                .where(QueryRunRow.session_id == session_id)
                .order_by(QueryRunRow.created_at.desc(), QueryRunRow.seq.desc())
                .limit(1)
            )
            if run is None:
                raise KeyError("run")
            if run.status in {"queued", "running"}:
                raise ActiveQueryRunError("Cannot edit results while a check run is active.")
            result = session.scalar(
                select(QueryRunResultRow).where(
                    QueryRunResultRow.run_id == run.id,
                    QueryRunResultRow.file_id == file_id,
                )
            )
            if result is None:
                raise KeyError("file")

            if "verdict" in fields_set:
                if verdict is not None and verdict not in {"correct", "wrong", "redo"}:
                    raise ValueError("verdict must be correct, wrong, redo or null.")
                result.verdict = verdict

            if "reason" in fields_set:
                if reason is None:
                    result.reason = None
                else:
                    if len(reason) > 1000:
                        raise ValueError("reason must be at most 1000 characters.")
                    result.reason = reason.strip() or None

            if "master_id" in fields_set:
                if master_id is None or (isinstance(master_id, str) and not master_id.strip()):
                    result.user_master_id = None
                    sheet_valid = False
                    if result.sheet_master_id:
                        sheet_valid = (
                            session.scalar(
                                select(QuerySessionFileRow.id).where(
                                    QuerySessionFileRow.query_session_id == session_id,
                                    QuerySessionFileRow.id == result.sheet_master_id,
                                    QuerySessionFileRow.kind == "master",
                                )
                            )
                            is not None
                        )
                    if sheet_valid:
                        result.master_id = result.sheet_master_id
                        result.sort_status = "sorted"
                        result.master_source = "sheet"
                    else:
                        result.master_id = result.auto_master_id
                        result.sort_status = result.auto_sort_status
                        result.master_source = (
                            "sorter"
                            if (result.auto_master_id is not None or result.auto_sort_status is not None)
                            else None
                        )
                else:
                    exists = session.scalar(
                        select(QuerySessionFileRow.id).where(
                            QuerySessionFileRow.query_session_id == session_id,
                            QuerySessionFileRow.id == master_id,
                            QuerySessionFileRow.kind == "master",
                        )
                    )
                    if exists is None:
                        raise ValueError("master_id must be a master shot of this session.")
                    result.user_master_id = master_id
                    result.master_id = master_id
                    result.sort_status = "sorted"
                    result.master_source = "user"

            run_id = run.id
        updated = self.get(run_id)
        if updated is None:
            raise RuntimeError("Updated query run could not be read.")
        return updated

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


def prepare_session_master_features(session_id: str) -> dict | None:
    """Prepare Lab background features for all master shots in a query session."""
    from app.services.matching.master_sort import prepare_master_features

    query_session = session_store.get(session_id)
    if query_session is None or not query_session.master_shots:
        return None
    try:
        return prepare_master_features([
            {"master_id": master.id, "image": session_store.file_path(master).read_bytes()}
            for master in query_session.master_shots
        ])
    except Exception as exc:
        return {
            "decoded": [],
            "valid_masters": [],
            "master_errors": [{"error": f"{type(exc).__name__}: {str(exc)[:160]}"}],
        }


def inspect_image_bytes(data: bytes, image_id: str, master_features: dict | None) -> dict:
    """Preprocess, detect with local YOLOX, and sort one image against prepared masters."""
    from app.services.matching.master_sort import sort_shot_with_master_features

    prepared = preprocess.prepare(
        data,
        max_dimension=CV_IMAGE_MAX_DIMENSION,
        max_bytes=QUERY_MAX_IMAGE_BYTES,
    )
    if prepared.status != "ok" or prepared.image is None:
        sort_result = (
            sort_shot_with_master_features(master_features, data, image_id)
            if master_features is not None
            else None
        )
        return {
            "status": "failed",
            "detector_unavailable": False,
            "error": prepared.error or "Image could not be decoded.",
            "width": None,
            "height": None,
            "detections": [],
            "master_id": sort_result["master_id"] if sort_result else None,
            "sort_status": _sort_status(sort_result["status"]) if sort_result else None,
            "sort_reason": sort_result["reason"] if sort_result else None,
        }

    geometry = prepared.geometry()
    detected = detector.detect(prepared.image, geometry=geometry)
    if detected.get("status") in {"unavailable", "disabled"}:
        reason = detected.get("error") or "YOLOX detector became unavailable."
        return {
            "status": "failed",
            "detector_unavailable": True,
            "error": f"YOLOX detector unavailable: {reason}",
            "width": geometry["width"],
            "height": geometry["height"],
            "detections": [],
            "master_id": None,
            "sort_status": None,
            "sort_reason": None,
        }

    sort_result = (
        sort_shot_with_master_features(master_features, data, image_id)
        if master_features is not None
        else None
    )
    if detected.get("status") != "ok":
        return {
            "status": "failed",
            "detector_unavailable": False,
            "error": detected.get("error") or "YOLOX detection failed for this image.",
            "width": geometry["width"],
            "height": geometry["height"],
            "detections": [],
            "master_id": sort_result["master_id"] if sort_result else None,
            "sort_status": _sort_status(sort_result["status"]) if sort_result else None,
            "sort_reason": sort_result["reason"] if sort_result else None,
        }

    return {
        "status": "done",
        "detector_unavailable": False,
        "error": None,
        "width": geometry["width"],
        "height": geometry["height"],
        "detections": _detections(detected.get("detections") or []),
        "master_id": sort_result["master_id"] if sort_result else None,
        "sort_status": _sort_status(sort_result["status"]) if sort_result else None,
        "sort_reason": sort_result["reason"] if sort_result else None,
    }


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

    master_features = prepare_session_master_features(run.session_id)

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
            outcome = inspect_image_bytes(data, file_record.id, master_features)
            if outcome["detector_unavailable"]:
                store.fail(run_id, outcome["error"])
                return
            store.save_result(
                run_id,
                initial_result.file_id,
                status=outcome["status"],
                error=outcome["error"],
                width=outcome["width"],
                height=outcome["height"],
                detections=outcome["detections"],
                master_id=outcome["master_id"],
                sort_status=outcome["sort_status"],
                sort_reason=outcome["sort_reason"],
            )
        except Exception as exc:
            store.save_result(
                run_id,
                initial_result.file_id,
                status="failed",
                error=f"{type(exc).__name__}: {str(exc)[:240]}",
            )
    store.finish(run_id)
