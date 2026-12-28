import json
import os
import shutil
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import delete, select, update

from app.config import DATABASE_URL, QUERY_SESSION_DIR
from app.models import (
    QueryPlanShotRow,
    QueryRedoCounterRow,
    QueryRedoPromptRow,
    QueryRedoTakeRow,
    QueryRunResultRow,
    QueryRunRow,
    QuerySessionFileRow,
    QuerySessionRow,
)
from app.services import database
from app.services.query_sessions import clean_name

BATCH_ERROR_MESSAGE = "Batch needs shots from the same master."
RECHECK_RESTART_ERROR = "Stopped by a restart. Check again."
MAX_REDO_FILE_IDS = 200
MAX_PROMPT_TEXT_LENGTH = 4000
MAX_TAKE_REASON_LENGTH = 1000


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat()


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


def take_url(session_id: str, prompt_id: str, take_id: str) -> str:
    return f"/api/query-sessions/{session_id}/redo-prompts/{prompt_id}/takes/{take_id}"


def build_prompt_text(
    *,
    mode: str,
    shot_names: list[str],
    master_name: str | None,
    reasons: list[tuple[str, str]],
    instruction: str | None,
    original_prompts: list[tuple[str, str]] | None = None,
) -> str:
    """Deterministic fixed-template prompt built only from known facts."""
    lines: list[str] = []
    if mode == "batch":
        lines.append("Regenerate shots: " + ", ".join(shot_names))
    else:
        lines.append(f"Regenerate shot: {shot_names[0]}")
    if master_name:
        lines.append(f"Master shot: {master_name}")
    if len(reasons) == 1 and mode == "individual":
        lines.append(f"Issue: {reasons[0][1]}")
    elif reasons:
        lines.append("Issues:")
        for shot_name, reason in reasons:
            lines.append(f"- {shot_name}: {reason}")
    if instruction:
        lines.append(f"Instruction: {instruction}")
    prompts = [(name, text.strip()) for name, text in (original_prompts or []) if text and text.strip()]
    if len(prompts) == 1 and mode == "individual":
        lines.append(f"Original prompt:\n{prompts[0][1]}")
    elif prompts:
        lines.append("Original prompt:")
        for shot_name, prompt_text in prompts:
            lines.append(f"- {shot_name}: {prompt_text}")
    return "\n".join(lines)


class RedoConflictError(ValueError):
    """Raised when a recheck or next-prompt action conflicts with current state."""


@dataclass(frozen=True)
class QueryRedoVersionRecord:
    for_take: int
    text: str
    created_at: datetime


@dataclass(frozen=True)
class QueryRedoTakeRecord:
    take: int
    id: str
    prompt_id: str
    session_id: str
    name: str
    storage_key: str
    mime_type: str
    size_bytes: int
    created_at: datetime
    check_status: str
    error: str | None
    width: int | None
    height: int | None
    detections: list[dict]
    master_id: str | None
    sort_status: str | None
    sort_reason: str | None
    verdict: str | None
    reason: str | None


@dataclass(frozen=True)
class QueryRedoPromptRecord:
    id: str
    session_id: str
    code: str
    mode: str
    file_ids: list[str]
    master_id: str | None
    text: str
    versions: list[QueryRedoVersionRecord]
    created_at: datetime
    updated_at: datetime
    takes: list[QueryRedoTakeRecord]


def _parse_versions(raw_json: str | None, fallback_text: str, fallback_created_at: str) -> list[dict]:
    try:
        parsed = json.loads(raw_json or "[]")
    except (TypeError, json.JSONDecodeError):
        parsed = []
    if not isinstance(parsed, list) or len(parsed) == 0:
        return [{"for_take": 2, "text": fallback_text, "created_at": fallback_created_at}]
    return parsed


def _take_record(row: QueryRedoTakeRow) -> QueryRedoTakeRecord:
    try:
        detections = json.loads(row.detections_json or "[]")
    except (TypeError, json.JSONDecodeError):
        detections = []
    return QueryRedoTakeRecord(
        take=row.take,
        id=row.id,
        prompt_id=row.prompt_id,
        session_id=row.session_id,
        name=row.name,
        storage_key=row.storage_key,
        mime_type=row.mime_type,
        size_bytes=row.size_bytes,
        created_at=_parse(row.created_at),
        check_status=row.check_status or "none",
        error=row.error,
        width=row.width,
        height=row.height,
        detections=detections if isinstance(detections, list) else [],
        master_id=row.master_id,
        sort_status=row.sort_status,
        sort_reason=row.sort_reason,
        verdict=row.verdict,
        reason=row.reason,
    )


class QueryRedoStore:
    def __init__(self, root: Path, db_path: Path | None = None):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.db_path = Path(db_path) if db_path else self.root.parent / "imgqa.db"
        if db_path:
            self._url = database.sqlite_url(self.db_path)
        elif os.getenv("DATABASE_URL", "").strip():
            self._url = DATABASE_URL
        else:
            self._url = database.sqlite_url(self.db_path)
        self._factory = database.make_session_factory(self._url)
        self._lock = threading.RLock()

    def close(self) -> None:
        database.get_engine(self._url).dispose()

    def _take_path(self, record: QueryRedoTakeRecord) -> Path:
        path = (self.root / record.storage_key).resolve()
        if self.root.resolve() not in path.parents:
            raise ValueError("Stored redo take path escaped the query session storage root.")
        return path

    def _prompt_record(self, session, row: QueryRedoPromptRow) -> QueryRedoPromptRecord:
        take_rows = session.scalars(
            select(QueryRedoTakeRow)
            .where(QueryRedoTakeRow.prompt_id == row.id)
            .order_by(QueryRedoTakeRow.seq)
        ).all()
        try:
            file_ids = json.loads(row.file_ids_json or "[]")
        except (TypeError, json.JSONDecodeError):
            file_ids = []
        raw_versions = _parse_versions(row.versions_json, row.text, row.created_at)
        versions = [
            QueryRedoVersionRecord(
                for_take=int(item["for_take"]),
                text=str(item["text"]),
                created_at=_parse(str(item["created_at"])),
            )
            for item in raw_versions
        ]
        return QueryRedoPromptRecord(
            id=row.id,
            session_id=row.session_id,
            code=row.code,
            mode=row.mode,
            file_ids=file_ids if isinstance(file_ids, list) else [],
            master_id=row.master_id,
            text=row.text,
            versions=versions,
            created_at=_parse(row.created_at),
            updated_at=_parse(row.updated_at),
            takes=[_take_record(item) for item in take_rows],
        )

    def _next_code(self, session, session_id: str) -> str:
        counter = session.get(QueryRedoCounterRow, session_id)
        if counter is None:
            counter = QueryRedoCounterRow(session_id=session_id, next_code=1)
            session.add(counter)
            session.flush()
        num = counter.next_code
        counter.next_code = num + 1
        return f"R-{num:03d}"

    def list_prompts(self, session_id: str) -> list[QueryRedoPromptRecord]:
        with self._factory() as session:
            if session.get(QuerySessionRow, session_id) is None:
                raise KeyError(session_id)
            rows = session.scalars(
                select(QueryRedoPromptRow)
                .where(QueryRedoPromptRow.session_id == session_id)
                .order_by(QueryRedoPromptRow.seq)
            ).all()
            return [self._prompt_record(session, item) for item in rows]

    def get_prompt(self, session_id: str, prompt_id: str) -> QueryRedoPromptRecord | None:
        with self._factory() as session:
            row = session.scalar(
                select(QueryRedoPromptRow).where(
                    QueryRedoPromptRow.session_id == session_id,
                    QueryRedoPromptRow.id == prompt_id,
                )
            )
            return self._prompt_record(session, row) if row is not None else None

    def get_prompt_by_id(self, prompt_id: str) -> QueryRedoPromptRecord | None:
        with self._factory() as session:
            row = session.scalar(
                select(QueryRedoPromptRow).where(QueryRedoPromptRow.id == prompt_id)
            )
            return self._prompt_record(session, row) if row is not None else None

    def create_prompts(
        self,
        session_id: str,
        *,
        mode: str,
        file_ids: list[str],
        instruction: str | None = None,
    ) -> list[QueryRedoPromptRecord]:
        if mode not in {"individual", "batch"}:
            raise ValueError("mode must be individual or batch.")
        if not file_ids:
            raise ValueError("Select at least one shot.")
        if len(file_ids) > MAX_REDO_FILE_IDS:
            raise ValueError(f"At most {MAX_REDO_FILE_IDS} shots per request.")
        if len(set(file_ids)) != len(file_ids):
            raise ValueError("Duplicate shot IDs are not allowed.")

        clean_instruction = (instruction or "").strip() or None

        with self._lock, self._factory.begin() as session:
            if session.get(QuerySessionRow, session_id) is None:
                raise KeyError(session_id)

            all_files = session.scalars(
                select(QuerySessionFileRow).where(
                    QuerySessionFileRow.query_session_id == session_id
                )
            ).all()
            shots_by_id = {f.id: f for f in all_files if f.kind == "shot"}
            masters_by_id = {f.id: f for f in all_files if f.kind == "master"}

            for fid in file_ids:
                if fid not in shots_by_id:
                    raise ValueError("Every file_id must be a shot of this session.")

            latest_run = session.scalar(
                select(QueryRunRow)
                .where(QueryRunRow.session_id == session_id)
                .order_by(QueryRunRow.created_at.desc(), QueryRunRow.seq.desc())
                .limit(1)
            )
            results_by_file: dict[str, QueryRunResultRow] = {}
            if latest_run is not None:
                result_rows = session.scalars(
                    select(QueryRunResultRow).where(QueryRunResultRow.run_id == latest_run.id)
                ).all()
                results_by_file = {item.file_id: item for item in result_rows}

            camera_prompt_by_file: dict[str, str] = {}
            for ps in session.scalars(
                select(QueryPlanShotRow).where(
                    QueryPlanShotRow.session_id == session_id,
                    QueryPlanShotRow.file_id.in_(file_ids),
                    QueryPlanShotRow.reuse_of.is_(None),
                )
            ).all():
                if ps.file_id and ps.camera_prompt and ps.camera_prompt.strip():
                    camera_prompt_by_file[ps.file_id] = ps.camera_prompt.strip()

            if mode == "batch":
                if len(file_ids) < 2:
                    raise ValueError(BATCH_ERROR_MESSAGE)
                master_ids = [
                    results_by_file[fid].master_id if fid in results_by_file else None
                    for fid in file_ids
                ]
                if any(mid is None for mid in master_ids) or len(set(master_ids)) != 1:
                    raise ValueError(BATCH_ERROR_MESSAGE)
                shared_master_id = master_ids[0]
                master_name = masters_by_id[shared_master_id].name if shared_master_id in masters_by_id else None
                shot_names = [shots_by_id[fid].name for fid in file_ids]
                reasons = [
                    (shots_by_id[fid].name, results_by_file[fid].reason.strip())
                    for fid in file_ids
                    if fid in results_by_file and results_by_file[fid].reason and results_by_file[fid].reason.strip()
                ]
                original_prompts = [
                    (shots_by_id[fid].name, camera_prompt_by_file[fid])
                    for fid in file_ids
                    if fid in camera_prompt_by_file
                ]
                text = build_prompt_text(
                    mode="batch",
                    shot_names=shot_names,
                    master_name=master_name,
                    reasons=reasons,
                    instruction=clean_instruction,
                    original_prompts=original_prompts,
                )
                now = _iso(_now())
                prompt_id = uuid.uuid4().hex
                code = self._next_code(session, session_id)
                versions = [{"for_take": 2, "text": text, "created_at": now}]
                session.add(
                    QueryRedoPromptRow(
                        id=prompt_id,
                        session_id=session_id,
                        code=code,
                        mode="batch",
                        file_ids_json=json.dumps(file_ids, separators=(",", ":")),
                        master_id=shared_master_id,
                        text=text,
                        versions_json=json.dumps(versions, separators=(",", ":")),
                        next_take=2,
                        created_at=now,
                        updated_at=now,
                    )
                )
                created_ids = [prompt_id]
            else:
                created_ids = []
                for fid in file_ids:
                    res = results_by_file.get(fid)
                    mid = res.master_id if res is not None else None
                    master_name = masters_by_id[mid].name if mid and mid in masters_by_id else None
                    shot_name = shots_by_id[fid].name
                    reasons = (
                        [(shot_name, res.reason.strip())]
                        if res is not None and res.reason and res.reason.strip()
                        else []
                    )
                    original_prompts = (
                        [(shot_name, camera_prompt_by_file[fid])]
                        if fid in camera_prompt_by_file
                        else []
                    )
                    text = build_prompt_text(
                        mode="individual",
                        shot_names=[shot_name],
                        master_name=master_name,
                        reasons=reasons,
                        instruction=clean_instruction,
                        original_prompts=original_prompts,
                    )
                    now = _iso(_now())
                    prompt_id = uuid.uuid4().hex
                    code = self._next_code(session, session_id)
                    versions = [{"for_take": 2, "text": text, "created_at": now}]
                    session.add(
                        QueryRedoPromptRow(
                            id=prompt_id,
                            session_id=session_id,
                            code=code,
                            mode="individual",
                            file_ids_json=json.dumps([fid], separators=(",", ":")),
                            master_id=mid,
                            text=text,
                            versions_json=json.dumps(versions, separators=(",", ":")),
                            next_take=2,
                            created_at=now,
                            updated_at=now,
                        )
                    )
                    created_ids.append(prompt_id)

        with self._factory() as session:
            rows = session.scalars(
                select(QueryRedoPromptRow)
                .where(
                    QueryRedoPromptRow.session_id == session_id,
                    QueryRedoPromptRow.id.in_(created_ids),
                )
                .order_by(QueryRedoPromptRow.seq)
            ).all()
            return [self._prompt_record(session, item) for item in rows]

    def update_prompt_text(self, session_id: str, prompt_id: str, text: str) -> QueryRedoPromptRecord | None:
        if len(text) > MAX_PROMPT_TEXT_LENGTH:
            raise ValueError(f"text must be at most {MAX_PROMPT_TEXT_LENGTH} characters.")
        with self._lock, self._factory.begin() as session:
            row = session.scalar(
                select(QueryRedoPromptRow).where(
                    QueryRedoPromptRow.session_id == session_id,
                    QueryRedoPromptRow.id == prompt_id,
                )
            )
            if row is None:
                return None
            versions = _parse_versions(row.versions_json, row.text, row.created_at)
            target_for_take = int(versions[-1]["for_take"])
            newest_take = session.scalar(
                select(QueryRedoTakeRow.take)
                .where(QueryRedoTakeRow.prompt_id == prompt_id)
                .order_by(QueryRedoTakeRow.take.desc())
                .limit(1)
            )
            if newest_take is not None and newest_take >= target_for_take:
                raise RedoConflictError(
                    "This prompt already has its image. Make a new prompt for the next take."
                )
            row.text = text
            versions[-1]["text"] = text
            row.versions_json = json.dumps(versions, separators=(",", ":"))
            row.updated_at = _iso(_now())
        return self.get_prompt(session_id, prompt_id)

    def delete_prompt(self, session_id: str, prompt_id: str) -> bool:
        with self._lock:
            if self.get_prompt(session_id, prompt_id) is None:
                return False
            prompt_dir = self.root / session_id / "redo" / prompt_id
            quarantine = self.root / session_id / "redo" / f".delete-{prompt_id}-{uuid.uuid4().hex}"
            moved = False
            if prompt_dir.exists():
                os.replace(prompt_dir, quarantine)
                moved = True
            try:
                with self._factory.begin() as session:
                    result = session.execute(
                        delete(QueryRedoPromptRow).where(
                            QueryRedoPromptRow.session_id == session_id,
                            QueryRedoPromptRow.id == prompt_id,
                        )
                    )
                    if not result.rowcount:
                        if moved:
                            os.replace(quarantine, prompt_dir)
                        return False
            except Exception:
                if moved and quarantine.exists():
                    os.replace(quarantine, prompt_dir)
                raise
            if moved:
                shutil.rmtree(quarantine, ignore_errors=True)
            return True

    def add_take(
        self,
        session_id: str,
        prompt_id: str,
        *,
        name: str,
        ext: str,
        mime_type: str,
        data: bytes,
    ) -> QueryRedoTakeRecord:
        with self._lock:
            with self._factory() as session:
                prompt_row = session.scalar(
                    select(QueryRedoPromptRow).where(
                        QueryRedoPromptRow.session_id == session_id,
                        QueryRedoPromptRow.id == prompt_id,
                    )
                )
                if prompt_row is None:
                    raise KeyError(prompt_id)

            take_id = uuid.uuid4().hex
            storage_key = f"{session_id}/redo/{prompt_id}/{take_id}{ext}"
            target_path = (self.root / storage_key).resolve()
            if self.root.resolve() not in target_path.parents:
                raise ValueError("Stored redo take path escaped the query session storage root.")
            target_path.parent.mkdir(parents=True, exist_ok=True)
            temporary_path = target_path.with_name(f".{take_id}.upload")
            try:
                temporary_path.write_bytes(data)
                os.replace(temporary_path, target_path)
                with self._factory.begin() as session:
                    prompt_row = session.scalar(
                        select(QueryRedoPromptRow).where(
                            QueryRedoPromptRow.session_id == session_id,
                            QueryRedoPromptRow.id == prompt_id,
                        )
                    )
                    if prompt_row is None:
                        raise KeyError(prompt_id)
                    versions = _parse_versions(prompt_row.versions_json, prompt_row.text, prompt_row.created_at)
                    target_for_take = int(versions[-1]["for_take"])
                    take_number = max(prompt_row.next_take, target_for_take)
                    prompt_row.next_take = take_number + 1
                    prompt_row.updated_at = _iso(_now())
                    created_at = _now()
                    take_row = QueryRedoTakeRow(
                        id=take_id,
                        prompt_id=prompt_id,
                        session_id=session_id,
                        take=take_number,
                        name=clean_name(name),
                        storage_key=storage_key,
                        mime_type=mime_type,
                        size_bytes=len(data),
                        created_at=_iso(created_at),
                        check_status="none",
                        detections_json="[]",
                    )
                    session.add(take_row)
                    session.flush()
                    record = _take_record(take_row)
            except Exception:
                temporary_path.unlink(missing_ok=True)
                target_path.unlink(missing_ok=True)
                raise
            return record

    def get_take(self, session_id: str, prompt_id: str, take_id: str) -> QueryRedoTakeRecord | None:
        with self._factory() as session:
            row = session.scalar(
                select(QueryRedoTakeRow).where(
                    QueryRedoTakeRow.session_id == session_id,
                    QueryRedoTakeRow.prompt_id == prompt_id,
                    QueryRedoTakeRow.id == take_id,
                )
            )
            return _take_record(row) if row is not None else None

    def take_path(self, record: QueryRedoTakeRecord) -> Path:
        return self._take_path(record)

    def start_recheck(self, session_id: str, prompt_id: str) -> QueryRedoPromptRecord:
        with self._lock, self._factory.begin() as session:
            prompt_row = session.scalar(
                select(QueryRedoPromptRow).where(
                    QueryRedoPromptRow.session_id == session_id,
                    QueryRedoPromptRow.id == prompt_id,
                )
            )
            if prompt_row is None:
                raise KeyError(prompt_id)
            take_rows = session.scalars(
                select(QueryRedoTakeRow)
                .where(QueryRedoTakeRow.prompt_id == prompt_id)
                .order_by(QueryRedoTakeRow.seq)
            ).all()
            if any(t.check_status == "waiting" for t in take_rows):
                raise RedoConflictError("A recheck is already running for this prompt.")
            pending_rows = [t for t in take_rows if t.check_status in {"none", "failed"}]
            if not pending_rows:
                raise RedoConflictError("There are no unchecked or failed takes to check.")
            for row in pending_rows:
                row.check_status = "waiting"
                row.error = None
            prompt_row.updated_at = _iso(_now())
        updated = self.get_prompt(session_id, prompt_id)
        if updated is None:
            raise KeyError(prompt_id)
        return updated

    def save_take_check(
        self,
        prompt_id: str,
        take_id: str,
        *,
        status: str,
        error: str | None = None,
        width: int | None = None,
        height: int | None = None,
        detections: list[dict] | None = None,
        master_id: str | None = None,
        sort_status: str | None = None,
        sort_reason: str | None = None,
    ) -> bool:
        with self._lock, self._factory.begin() as session:
            take_row = session.scalar(
                select(QueryRedoTakeRow).where(
                    QueryRedoTakeRow.prompt_id == prompt_id,
                    QueryRedoTakeRow.id == take_id,
                )
            )
            if take_row is None or take_row.check_status != "waiting":
                return False
            take_row.check_status = status
            take_row.error = error
            take_row.width = width
            take_row.height = height
            take_row.detections_json = json.dumps(detections or [], separators=(",", ":"))
            take_row.master_id = master_id
            take_row.sort_status = sort_status
            take_row.sort_reason = sort_reason
            return True

    def fail_waiting_takes(self, prompt_id: str, error: str) -> int:
        with self._lock, self._factory.begin() as session:
            res = session.execute(
                update(QueryRedoTakeRow)
                .where(
                    QueryRedoTakeRow.prompt_id == prompt_id,
                    QueryRedoTakeRow.check_status == "waiting",
                )
                .values(check_status="failed", error=error)
            )
            return int(res.rowcount or 0)

    def recover_interrupted_rechecks(self) -> int:
        with self._lock, self._factory.begin() as session:
            res = session.execute(
                update(QueryRedoTakeRow)
                .where(QueryRedoTakeRow.check_status == "waiting")
                .values(check_status="failed", error=RECHECK_RESTART_ERROR)
            )
            return int(res.rowcount or 0)

    def update_take(
        self,
        session_id: str,
        prompt_id: str,
        take_id: str,
        *,
        fields_set: set[str],
        verdict: str | None = None,
        reason: str | None = None,
    ) -> QueryRedoPromptRecord:
        with self._lock, self._factory.begin() as session:
            prompt_row = session.scalar(
                select(QueryRedoPromptRow).where(
                    QueryRedoPromptRow.session_id == session_id,
                    QueryRedoPromptRow.id == prompt_id,
                )
            )
            if prompt_row is None:
                raise KeyError("prompt")
            take_row = session.scalar(
                select(QueryRedoTakeRow).where(
                    QueryRedoTakeRow.session_id == session_id,
                    QueryRedoTakeRow.prompt_id == prompt_id,
                    QueryRedoTakeRow.id == take_id,
                )
            )
            if take_row is None:
                raise KeyError("take")

            if "verdict" in fields_set:
                if verdict is not None and verdict not in {"correct", "wrong", "redo"}:
                    raise ValueError("verdict must be correct, wrong, redo or null.")
                take_row.verdict = verdict

            if "reason" in fields_set:
                if reason is None:
                    take_row.reason = None
                else:
                    if len(reason) > MAX_TAKE_REASON_LENGTH:
                        raise ValueError(f"reason must be at most {MAX_TAKE_REASON_LENGTH} characters.")
                    take_row.reason = reason.strip() or None

            prompt_row.updated_at = _iso(_now())

        updated = self.get_prompt(session_id, prompt_id)
        if updated is None:
            raise KeyError("prompt")
        return updated

    def create_next_version(
        self,
        session_id: str,
        prompt_id: str,
        *,
        instruction: str | None = None,
    ) -> QueryRedoPromptRecord:
        clean_instruction = (instruction or "").strip() or None

        with self._lock, self._factory.begin() as session:
            prompt_row = session.scalar(
                select(QueryRedoPromptRow).where(
                    QueryRedoPromptRow.session_id == session_id,
                    QueryRedoPromptRow.id == prompt_id,
                )
            )
            if prompt_row is None:
                raise KeyError(prompt_id)

            take_rows = session.scalars(
                select(QueryRedoTakeRow)
                .where(QueryRedoTakeRow.prompt_id == prompt_id)
                .order_by(QueryRedoTakeRow.take.desc())
            ).all()
            if not take_rows:
                raise RedoConflictError("Upload and mark a take before creating the next prompt.")

            newest_take = take_rows[0]
            if newest_take.verdict not in {"wrong", "redo"}:
                raise RedoConflictError(
                    "Mark the newest take as Wrong or Redo before creating the next prompt."
                )

            versions = _parse_versions(prompt_row.versions_json, prompt_row.text, prompt_row.created_at)
            newest_version_for = int(versions[-1]["for_take"])
            if newest_take.take < newest_version_for:
                raise RedoConflictError(
                    "A newer prompt version is already waiting for its image."
                )

            next_for_take = max(prompt_row.next_take, newest_take.take + 1)

            try:
                file_ids = json.loads(prompt_row.file_ids_json or "[]")
            except (TypeError, json.JSONDecodeError):
                file_ids = []

            all_files = session.scalars(
                select(QuerySessionFileRow).where(
                    QuerySessionFileRow.query_session_id == session_id
                )
            ).all()
            shots_by_id = {f.id: f.name for f in all_files if f.kind == "shot"}
            masters_by_id = {f.id: f.name for f in all_files if f.kind == "master"}

            shot_names = [shots_by_id.get(fid, "removed shot") for fid in file_ids] or ["shot"]
            effective_master_id = newest_take.master_id or prompt_row.master_id
            master_name = masters_by_id.get(effective_master_id) if effective_master_id else None

            last_marked = next((t for t in take_rows if t.verdict is not None), newest_take)
            reasons = (
                [(f"take {last_marked.take}", last_marked.reason.strip())]
                if last_marked.reason and last_marked.reason.strip()
                else []
            )
            if prompt_row.mode == "individual" and reasons:
                reasons = [(shot_names[0], reasons[0][1])]

            original_prompts = []
            if file_ids:
                cam_map = {
                    ps.file_id: ps.camera_prompt.strip()
                    for ps in session.scalars(
                        select(QueryPlanShotRow).where(
                            QueryPlanShotRow.session_id == session_id,
                            QueryPlanShotRow.file_id.in_(file_ids),
                            QueryPlanShotRow.reuse_of.is_(None),
                        )
                    ).all()
                    if ps.file_id and ps.camera_prompt and ps.camera_prompt.strip()
                }
                original_prompts = [
                    (shots_by_id.get(fid, "removed shot"), cam_map[fid])
                    for fid in file_ids
                    if fid in cam_map
                ]

            text = build_prompt_text(
                mode=prompt_row.mode,
                shot_names=shot_names,
                master_name=master_name,
                reasons=reasons,
                instruction=clean_instruction,
                original_prompts=original_prompts,
            )
            now = _iso(_now())
            versions.append({"for_take": next_for_take, "text": text, "created_at": now})
            prompt_row.versions_json = json.dumps(versions, separators=(",", ":"))
            prompt_row.text = text
            prompt_row.updated_at = now

        updated = self.get_prompt(session_id, prompt_id)
        if updated is None:
            raise KeyError(prompt_id)
        return updated


store = QueryRedoStore(QUERY_SESSION_DIR)


def execute_recheck(prompt_id: str) -> None:
    """Recheck all waiting takes of one redo prompt using the shared run helpers."""
    from app.services import query_runs

    prompt = store.get_prompt_by_id(prompt_id)
    if prompt is None:
        return

    waiting_takes = [t for t in prompt.takes if t.check_status == "waiting"]
    if not waiting_takes:
        return

    try:
        ready = query_runs.detector.readiness()
    except Exception as exc:
        store.fail_waiting_takes(
            prompt_id,
            f"YOLOX detector unavailable: readiness check failed ({type(exc).__name__}).",
        )
        return
    if not ready.get("ready"):
        detail = str(ready.get("error") or "YOLOX model readiness check failed.")
        store.fail_waiting_takes(prompt_id, f"YOLOX detector unavailable: {detail}")
        return

    master_features = query_runs.prepare_session_master_features(prompt.session_id)

    for take in waiting_takes:
        current = store.get_prompt_by_id(prompt_id)
        if current is None:
            return
        try:
            path = store.take_path(take)
            if not path.is_file():
                store.save_take_check(
                    prompt_id,
                    take.id,
                    status="failed",
                    error="Image file is missing on disk.",
                )
                continue
            data = path.read_bytes()
            outcome = query_runs.inspect_image_bytes(data, take.id, master_features)
            if outcome["detector_unavailable"]:
                store.fail_waiting_takes(prompt_id, outcome["error"])
                return
            store.save_take_check(
                prompt_id,
                take.id,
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
            store.save_take_check(
                prompt_id,
                take.id,
                status="failed",
                error=f"{type(exc).__name__}: {str(exc)[:240]}",
            )
