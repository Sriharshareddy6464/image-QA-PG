import json
import os
import shutil
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.exc import SQLAlchemyError

from app.config import DATABASE_URL
from app.models import (
    AssetAnalysisRow,
    AssetRow,
    BatchAssetRow,
    BatchCharacterRow,
    BatchEnvironmentRow,
    BatchJobRow,
    BatchMessageRow,
    BatchPromptRow,
    BatchReferenceRow,
    BatchRow,
    BatchSceneRow,
    BatchShotRow,
    BatchVisualEvidenceRow,
    DetectionObjectRow,
    DetectionRunRow,
)
from app.services import database
from app.services.detection_evidence import (
    DetectionObjectRecord,
    DetectionRunRecord,
    object_record,
    run_record,
)

TITLE_LIMIT = 64
RUNNING = {"queued", "processing"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat()


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


def derive_batch_title(*candidates: str | None) -> str:
    for raw in candidates:
        if not raw:
            continue
        text = " ".join(raw.split())
        if text:
            return text if len(text) <= TITLE_LIMIT else text[: TITLE_LIMIT - 1].rstrip() + "…"
    return "Untitled Batch"


@dataclass
class BatchAsset:
    id: str
    category: str
    kind: str
    original_filename: str
    storage_key: str
    mime_type: str
    size_bytes: int
    uploaded_at: datetime
    processing_status: str
    is_active: bool
    extracted_text: str | None
    extracted_meta: str | None
    error: str | None


@dataclass
class BatchMessage:
    id: str
    role: str
    text: str
    created_at: datetime
    prompt_id: str | None = None


@dataclass
class BatchScene:
    id: str
    scene_index: int
    scene_key: str | None
    scene_heading: str | None
    location: str | None
    time_of_day: str | None
    description: str | None
    environment_name: str | None
    characters: list[str]
    source_asset_id: str | None
    source_reference: str | None
    source_kind: str | None


@dataclass
class BatchCharacter:
    id: str
    name: str
    description: str | None
    appearance: str | None
    costume: str | None
    accessories: str | None
    continuity_rules: str | None
    source_asset_id: str | None
    source_reference: str | None


@dataclass
class BatchEnvironment:
    id: str
    name: str
    description: str | None
    layout: str | None
    lighting: str | None
    atmosphere: str | None
    continuity_rules: str | None
    source_asset_id: str | None
    source_reference: str | None


@dataclass
class BatchShot:
    id: str
    scene_id: str | None
    scene_index: int | None
    shot_key: str | None
    shot_index: int
    shot_type: str | None
    camera_angle: str | None
    camera_position: str | None
    camera_movement: str | None
    framing: str | None
    composition: str | None
    action: str | None
    characters: str | None
    prompt_text: str | None
    source_asset_id: str | None
    source_row: int | None
    source_sheet: str | None


@dataclass
class BatchReference:
    id: str
    entity_type: str
    entity_name: str | None
    entity_id: str | None
    asset_id: str
    reference_type: str | None
    description: str | None


@dataclass
class BatchEvidence:
    id: str
    batch_id: str | None
    scope: str
    asset_id: str
    processor: str
    model_name: str | None
    evidence_type: str
    coordinates: dict | None
    confidence: float | None
    result: dict
    duration_ms: int | None
    created_at: datetime


@dataclass
class BatchJob:
    id: str
    batch_id: str | None
    asset_id: str | None
    scope: str
    session_id: str | None
    stage: str
    status: str
    attempts: int
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    duration_ms: int | None
    result: dict | None


@dataclass
class BatchPrompt:
    id: str
    scene_id: str | None
    scene_index: int | None
    request_text: str
    status: str
    output_text: str
    meta: dict | None
    created_at: datetime


@dataclass
class BatchState:
    id: str
    created_at: datetime
    updated_at: datetime
    status: str
    assets: list[BatchAsset] = field(default_factory=list)
    messages: list[BatchMessage] = field(default_factory=list)

    def title(self) -> str:
        first_user = next((m.text for m in self.messages if m.role == "user"), None)
        first_file = self.assets[0].original_filename if self.assets else None
        return derive_batch_title(first_user, first_file)

    def asset(self, asset_id: str) -> BatchAsset | None:
        return next((a for a in self.assets if a.id == asset_id), None)


@dataclass
class BatchListing:
    id: str
    created_at: datetime
    updated_at: datetime
    status: str
    title: str
    asset_count: int
    scene_count: int
    message_count: int
    prompt_count: int
    latest_message: str | None


@dataclass
class AssetAnalysis:
    id: str
    session_id: str
    asset_id: str
    status: str
    evidence: dict | None
    error: str | None
    created_at: datetime
    updated_at: datetime


def _json(value: str | None) -> dict | None:
    if not value:
        return None
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _asset(row: BatchAssetRow) -> BatchAsset:
    return BatchAsset(
        id=row.id,
        category=row.category,
        kind=row.kind,
        original_filename=row.original_filename,
        storage_key=row.storage_key,
        mime_type=row.mime_type,
        size_bytes=row.size_bytes,
        uploaded_at=_parse(row.uploaded_at),
        processing_status=row.processing_status,
        is_active=bool(row.is_active),
        extracted_text=row.extracted_text,
        extracted_meta=row.extracted_meta,
        error=row.error,
    )


def _message(row: BatchMessageRow) -> BatchMessage:
    return BatchMessage(
        id=row.id,
        role=row.role,
        text=row.text,
        created_at=_parse(row.created_at),
        prompt_id=row.prompt_id,
    )


def _scene(row: BatchSceneRow) -> BatchScene:
    try:
        characters = json.loads(row.characters_json or "[]")
    except json.JSONDecodeError:
        characters = []
    return BatchScene(
        id=row.id,
        scene_index=row.scene_index,
        scene_key=row.scene_key,
        scene_heading=row.scene_heading,
        location=row.location,
        time_of_day=row.time_of_day,
        description=row.description,
        environment_name=row.environment_name,
        characters=[str(item) for item in characters if str(item).strip()],
        source_asset_id=row.source_asset_id,
        source_reference=row.source_reference,
        source_kind=row.source_kind,
    )


def _character(row: BatchCharacterRow) -> BatchCharacter:
    return BatchCharacter(
        id=row.id,
        name=row.name,
        description=row.description,
        appearance=row.appearance,
        costume=row.costume,
        accessories=row.accessories,
        continuity_rules=row.continuity_rules,
        source_asset_id=row.source_asset_id,
        source_reference=row.source_reference,
    )


def _environment(row: BatchEnvironmentRow) -> BatchEnvironment:
    return BatchEnvironment(
        id=row.id,
        name=row.name,
        description=row.description,
        layout=row.layout,
        lighting=row.lighting,
        atmosphere=row.atmosphere,
        continuity_rules=row.continuity_rules,
        source_asset_id=row.source_asset_id,
        source_reference=row.source_reference,
    )


def _shot(row: BatchShotRow) -> BatchShot:
    return BatchShot(
        id=row.id,
        scene_id=row.scene_id,
        scene_index=row.scene_index,
        shot_key=row.shot_key,
        shot_index=row.shot_index,
        shot_type=row.shot_type,
        camera_angle=row.camera_angle,
        camera_position=row.camera_position,
        camera_movement=row.camera_movement,
        framing=row.framing,
        composition=row.composition,
        action=row.action,
        characters=row.characters,
        prompt_text=row.prompt_text,
        source_asset_id=row.source_asset_id,
        source_row=row.source_row,
        source_sheet=row.source_sheet,
    )


def _reference(row: BatchReferenceRow) -> BatchReference:
    return BatchReference(
        id=row.id,
        entity_type=row.entity_type,
        entity_name=row.entity_name,
        entity_id=row.entity_id,
        asset_id=row.asset_id,
        reference_type=row.reference_type,
        description=row.description,
    )


def _evidence(row: BatchVisualEvidenceRow) -> BatchEvidence:
    return BatchEvidence(
        id=row.id,
        batch_id=row.batch_id,
        scope=row.scope,
        asset_id=row.asset_id,
        processor=row.processor,
        model_name=row.model_name,
        evidence_type=row.evidence_type,
        coordinates=_json(row.coordinates),
        confidence=row.confidence,
        result=_json(row.result_json) or {},
        duration_ms=row.duration_ms,
        created_at=_parse(row.created_at),
    )


def _job(row: BatchJobRow) -> BatchJob:
    return BatchJob(
        id=row.id,
        batch_id=row.batch_id,
        asset_id=row.asset_id,
        scope=row.scope,
        session_id=row.session_id,
        stage=row.stage,
        status=row.status,
        attempts=row.attempts,
        error=row.error,
        created_at=_parse(row.created_at),
        started_at=_parse(row.started_at) if row.started_at else None,
        finished_at=_parse(row.finished_at) if row.finished_at else None,
        duration_ms=row.duration_ms,
        result=_json(row.result_json),
    )


def _prompt(row: BatchPromptRow) -> BatchPrompt:
    return BatchPrompt(
        id=row.id,
        scene_id=row.scene_id,
        scene_index=row.scene_index,
        request_text=row.request_text,
        status=row.status,
        output_text=row.output_text,
        meta=_json(row.meta_json),
        created_at=_parse(row.created_at),
    )


def _delete_detection_rows(
    session,
    *,
    scope: str | None = None,
    session_id: str | None = None,
    batch_id: str | None = None,
    asset_id: str | None = None,
    run_id: str | None = None,
) -> int:
    statement = select(DetectionRunRow.id)
    if scope:
        statement = statement.where(DetectionRunRow.scope == scope)
    if session_id:
        statement = statement.where(DetectionRunRow.session_id == session_id)
    if batch_id:
        statement = statement.where(DetectionRunRow.batch_id == batch_id)
    if asset_id:
        statement = statement.where(DetectionRunRow.asset_id == asset_id)
    if run_id:
        statement = statement.where(DetectionRunRow.id == run_id)
    run_ids = statement.scalar_subquery()
    session.execute(
        delete(DetectionObjectRow).where(DetectionObjectRow.detection_run_id.in_(run_ids))
    )
    result = session.execute(delete(DetectionRunRow).where(DetectionRunRow.id.in_(run_ids)))
    return int(result.rowcount or 0)


def _analysis(row: AssetAnalysisRow) -> AssetAnalysis:
    return AssetAnalysis(
        id=row.id,
        session_id=row.session_id,
        asset_id=row.asset_id,
        status=row.status,
        evidence=_json(row.evidence_json),
        error=row.error,
        created_at=_parse(row.created_at),
        updated_at=_parse(row.updated_at),
    )


class BatchStore:
    """SQLAlchemy-backed Batch Sessions, jobs and local visual evidence."""

    def __init__(self, root: Path, db_path: Path | None = None):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.db_path = Path(db_path) if db_path else root.parent / "imgqa.db"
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

    # ---------------------------------------------------------------- batches

    def create(self) -> BatchState:
        batch_id = uuid.uuid4().hex[:12]
        created = _now()
        with self._lock, self._factory.begin() as session:
            session.add(
                BatchRow(
                    id=batch_id,
                    created_at=_iso(created),
                    updated_at=_iso(created),
                    status="draft",
                )
            )
        (self.root / batch_id).mkdir(parents=True, exist_ok=True)
        return BatchState(id=batch_id, created_at=created, updated_at=created, status="draft")

    def get(self, batch_id: str) -> BatchState | None:
        with self._factory() as session:
            row = session.get(BatchRow, batch_id)
            if row is None:
                return None
            asset_rows = session.scalars(
                select(BatchAssetRow)
                .where(BatchAssetRow.batch_id == batch_id)
                .order_by(BatchAssetRow.seq)
            ).all()
            message_rows = session.scalars(
                select(BatchMessageRow)
                .where(BatchMessageRow.batch_id == batch_id)
                .order_by(BatchMessageRow.seq)
            ).all()
            return BatchState(
                id=row.id,
                created_at=_parse(row.created_at),
                updated_at=_parse(row.updated_at),
                status=row.status,
                assets=[_asset(item) for item in asset_rows],
                messages=[_message(item) for item in message_rows],
            )

    def list_summaries(self, limit: int, offset: int) -> tuple[list[BatchListing], int]:
        asset_count = (
            select(func.count(BatchAssetRow.seq))
            .where(BatchAssetRow.batch_id == BatchRow.id)
            .scalar_subquery()
        )
        scene_count = (
            select(func.count(BatchSceneRow.seq))
            .where(BatchSceneRow.batch_id == BatchRow.id)
            .scalar_subquery()
        )
        message_count = (
            select(func.count(BatchMessageRow.seq))
            .where(BatchMessageRow.batch_id == BatchRow.id)
            .scalar_subquery()
        )
        prompt_count = (
            select(func.count(BatchPromptRow.seq))
            .where(BatchPromptRow.batch_id == BatchRow.id)
            .scalar_subquery()
        )
        latest_message = (
            select(BatchMessageRow.text)
            .where(BatchMessageRow.batch_id == BatchRow.id)
            .order_by(BatchMessageRow.seq.desc())
            .limit(1)
            .scalar_subquery()
        )
        first_user_message = (
            select(BatchMessageRow.text)
            .where(BatchMessageRow.batch_id == BatchRow.id, BatchMessageRow.role == "user")
            .order_by(BatchMessageRow.seq.asc())
            .limit(1)
            .scalar_subquery()
        )
        first_asset_name = (
            select(BatchAssetRow.original_filename)
            .where(BatchAssetRow.batch_id == BatchRow.id)
            .order_by(BatchAssetRow.seq.asc())
            .limit(1)
            .scalar_subquery()
        )
        statement = (
            select(
                BatchRow,
                asset_count.label("asset_count"),
                scene_count.label("scene_count"),
                message_count.label("message_count"),
                prompt_count.label("prompt_count"),
                latest_message.label("latest_message"),
                first_user_message.label("first_user_message"),
                first_asset_name.label("first_asset_name"),
            )
            .order_by(BatchRow.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
        with self._factory() as session:
            rows = session.execute(statement).all()
            total = session.scalar(select(func.count(BatchRow.id))) or 0

        listings = [
            BatchListing(
                id=row.BatchRow.id,
                created_at=_parse(row.BatchRow.created_at),
                updated_at=_parse(row.BatchRow.updated_at),
                status=row.BatchRow.status,
                title=derive_batch_title(row.first_user_message, row.first_asset_name),
                asset_count=row.asset_count,
                scene_count=row.scene_count,
                message_count=row.message_count,
                prompt_count=row.prompt_count,
                latest_message=row.latest_message,
            )
            for row in rows
        ]
        return listings, total

    def delete(self, batch_id: str) -> bool:
        with self._lock, self._factory.begin() as session:
            _delete_detection_rows(session, scope="batch", batch_id=batch_id)
            result = session.execute(delete(BatchRow).where(BatchRow.id == batch_id))
            removed = result.rowcount or 0
        if removed == 0:
            return False
        shutil.rmtree(self.root / batch_id, ignore_errors=True)
        return True

    def set_status(self, state: BatchState, status: str) -> None:
        moment = _now()
        with self._lock, self._factory.begin() as session:
            row = session.get(BatchRow, state.id)
            if row is not None:
                row.status = status
                row.updated_at = _iso(moment)
        state.status = status
        state.updated_at = moment

    def set_intelligence_meta(self, batch_id: str, meta: dict) -> None:
        with self._lock, self._factory.begin() as session:
            row = session.get(BatchRow, batch_id)
            if row is not None:
                row.conflicts_json = json.dumps(meta)

    def get_intelligence_meta(self, batch_id: str) -> dict:
        with self._factory() as session:
            row = session.get(BatchRow, batch_id)
            if row is None or not row.conflicts_json:
                return {}
            try:
                parsed = json.loads(row.conflicts_json)
            except json.JSONDecodeError:
                return {}
            return parsed if isinstance(parsed, dict) else {}

    # ----------------------------------------------------------------- assets

    def asset_path(self, asset: BatchAsset) -> Path:
        return self.root / asset.storage_key

    def add_asset(
        self,
        state: BatchState,
        *,
        category: str,
        kind: str,
        original_filename: str,
        ext: str,
        mime_type: str,
        data: bytes,
        processing_status: str = "uploaded",
        replaces: str | None = None,
        is_active: bool = True,
    ) -> BatchAsset:
        previous = state.asset(replaces) if replaces else None
        if replaces and previous is None:
            raise KeyError(replaces)

        asset_id = uuid.uuid4().hex[:12]
        storage_key = f"{state.id}/{asset_id}{ext}"
        record = BatchAsset(
            id=asset_id,
            category=category,
            kind=kind,
            original_filename=original_filename,
            storage_key=storage_key,
            mime_type=mime_type,
            size_bytes=len(data),
            uploaded_at=_now(),
            processing_status=processing_status,
            is_active=is_active,
            extracted_text=None,
            extracted_meta=None,
            error=None,
        )
        path = self.root / storage_key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

        moment = _now()
        try:
            with self._lock, self._factory.begin() as session:
                if previous is not None:
                    _delete_detection_rows(
                        session,
                        scope="batch",
                        batch_id=state.id,
                        asset_id=previous.id,
                    )
                    session.execute(
                        delete(BatchAssetRow).where(
                            BatchAssetRow.id == previous.id,
                            BatchAssetRow.batch_id == state.id,
                        )
                    )
                if is_active and kind in {"screenplay_script", "structured_script"}:
                    session.execute(
                        BatchAssetRow.__table__.update()
                        .where(
                            BatchAssetRow.batch_id == state.id,
                            BatchAssetRow.kind == kind,
                        )
                        .values(is_active=0)
                    )
                session.add(
                    BatchAssetRow(
                        id=record.id,
                        batch_id=state.id,
                        category=record.category,
                        kind=record.kind,
                        original_filename=record.original_filename,
                        storage_key=record.storage_key,
                        mime_type=record.mime_type,
                        size_bytes=record.size_bytes,
                        uploaded_at=_iso(record.uploaded_at),
                        processing_status=record.processing_status,
                        is_active=1 if record.is_active else 0,
                    )
                )
                row = session.get(BatchRow, state.id)
                if row is not None:
                    row.updated_at = _iso(moment)
        except SQLAlchemyError:
            path.unlink(missing_ok=True)
            raise

        if previous is not None:
            self.asset_path(previous).unlink(missing_ok=True)
            state.assets.remove(previous)
        state.assets.append(record)
        state.updated_at = moment
        return record

    def remove_asset(self, state: BatchState, asset_id: str) -> bool:
        asset = state.asset(asset_id)
        if asset is None:
            return False
        moment = _now()
        with self._lock, self._factory.begin() as session:
            result = session.execute(
                delete(BatchAssetRow).where(
                    BatchAssetRow.id == asset_id,
                    BatchAssetRow.batch_id == state.id,
                )
            )
            if not result.rowcount:
                return False
            _delete_detection_rows(
                session, scope="batch", batch_id=state.id, asset_id=asset_id
            )
            row = session.get(BatchRow, state.id)
            if row is not None:
                row.updated_at = _iso(moment)
        self.asset_path(asset).unlink(missing_ok=True)
        state.assets.remove(asset)
        state.updated_at = moment
        return True

    def activate_asset(self, state: BatchState, asset_id: str) -> bool:
        asset = state.asset(asset_id)
        if asset is None:
            return False
        with self._lock, self._factory.begin() as session:
            session.execute(
                BatchAssetRow.__table__.update()
                .where(
                    BatchAssetRow.batch_id == state.id,
                    BatchAssetRow.kind == asset.kind,
                )
                .values(is_active=0)
            )
            session.execute(
                BatchAssetRow.__table__.update()
                .where(BatchAssetRow.id == asset.id)
                .values(is_active=1)
            )
        for item in state.assets:
            if item.kind == asset.kind:
                item.is_active = item.id == asset.id
        return True

    def active_assets(self, batch_id: str, kind: str | None = None) -> list[BatchAsset]:
        with self._factory() as session:
            statement = select(BatchAssetRow).where(
                BatchAssetRow.batch_id == batch_id, BatchAssetRow.is_active == 1
            )
            if kind:
                statement = statement.where(BatchAssetRow.kind == kind)
            rows = session.scalars(statement.order_by(BatchAssetRow.seq)).all()
            return [_asset(row) for row in rows]

    def list_assets(self, batch_id: str) -> list[BatchAsset]:
        with self._factory() as session:
            rows = session.scalars(
                select(BatchAssetRow)
                .where(BatchAssetRow.batch_id == batch_id)
                .order_by(BatchAssetRow.seq)
            ).all()
            return [_asset(row) for row in rows]

    def asset_record(self, batch_id: str, asset_id: str) -> BatchAsset | None:
        with self._factory() as session:
            row = session.scalar(
                select(BatchAssetRow).where(
                    BatchAssetRow.batch_id == batch_id, BatchAssetRow.id == asset_id
                )
            )
            return _asset(row) if row else None

    def update_asset_processing(
        self,
        asset_id: str,
        *,
        status: str,
        extracted_text: str | None = None,
        extracted_meta: dict | None = None,
        error: str | None = None,
    ) -> None:
        with self._lock, self._factory.begin() as session:
            row = session.scalar(select(BatchAssetRow).where(BatchAssetRow.id == asset_id))
            if row is None:
                return
            row.processing_status = status
            row.extracted_text = extracted_text
            row.extracted_meta = json.dumps(extracted_meta) if extracted_meta else None
            row.error = error

    # ------------------------------------------------------------ intelligence

    def replace_intelligence(
        self,
        batch_id: str,
        *,
        scenes: list[dict],
        characters: list[dict],
        environments: list[dict],
        shots: list[dict],
        references: list[dict],
    ) -> dict[int, str]:
        """Replace all derived production rows for a batch in one transaction.

        Returns a mapping of scene_index -> scene id so shots can be linked.
        """
        scene_ids: dict[int, str] = {}
        with self._lock, self._factory.begin() as session:
            for model in (
                BatchShotRow,
                BatchSceneRow,
                BatchCharacterRow,
                BatchEnvironmentRow,
                BatchReferenceRow,
            ):
                session.execute(delete(model).where(model.batch_id == batch_id))

            character_ids: dict[str, str] = {}
            for item in characters:
                record_id = uuid.uuid4().hex[:12]
                character_ids[str(item.get("name", "")).strip().lower()] = record_id
                session.add(
                    BatchCharacterRow(
                        id=record_id,
                        batch_id=batch_id,
                        name=str(item.get("name", "")).strip()[:128] or "Unnamed character",
                        description=item.get("description"),
                        appearance=item.get("appearance"),
                        costume=item.get("costume"),
                        accessories=item.get("accessories"),
                        continuity_rules=item.get("continuity_rules"),
                        source_asset_id=item.get("source_asset_id"),
                        source_reference=item.get("source_reference"),
                    )
                )

            environment_ids: dict[str, str] = {}
            for item in environments:
                record_id = uuid.uuid4().hex[:12]
                environment_ids[str(item.get("name", "")).strip().lower()] = record_id
                session.add(
                    BatchEnvironmentRow(
                        id=record_id,
                        batch_id=batch_id,
                        name=str(item.get("name", "")).strip()[:128] or "Unnamed environment",
                        description=item.get("description"),
                        layout=item.get("layout"),
                        lighting=item.get("lighting"),
                        atmosphere=item.get("atmosphere"),
                        continuity_rules=item.get("continuity_rules"),
                        source_asset_id=item.get("source_asset_id"),
                        source_reference=item.get("source_reference"),
                    )
                )

            for item in scenes:
                record_id = uuid.uuid4().hex[:12]
                scene_ids[int(item.get("scene_index") or 0)] = record_id
                session.add(
                    BatchSceneRow(
                        id=record_id,
                        batch_id=batch_id,
                        scene_index=int(item.get("scene_index") or 0),
                        scene_key=item.get("scene_key"),
                        scene_heading=item.get("scene_heading"),
                        location=item.get("location"),
                        time_of_day=item.get("time_of_day"),
                        description=item.get("description"),
                        environment_name=item.get("environment_name"),
                        characters_json=json.dumps(item.get("characters") or []),
                        source_asset_id=item.get("source_asset_id"),
                        source_reference=item.get("source_reference"),
                        source_kind=item.get("source_kind"),
                    )
                )

            for item in shots:
                scene_index = item.get("scene_index")
                scene_id = item.get("scene_id")
                if scene_id is None and scene_index is not None:
                    scene_id = scene_ids.get(int(scene_index))
                session.add(
                    BatchShotRow(
                        id=uuid.uuid4().hex[:12],
                        batch_id=batch_id,
                        scene_id=scene_id,
                        scene_index=int(scene_index) if scene_index is not None else None,
                        shot_key=item.get("shot_key"),
                        shot_index=int(item.get("shot_index") or 1),
                        shot_type=item.get("shot_type"),
                        camera_angle=item.get("camera_angle"),
                        camera_position=item.get("camera_position"),
                        camera_movement=item.get("camera_movement"),
                        framing=item.get("framing"),
                        composition=item.get("composition"),
                        action=item.get("action"),
                        characters=item.get("characters"),
                        prompt_text=item.get("prompt_text"),
                        source_asset_id=item.get("source_asset_id"),
                        source_row=item.get("source_row"),
                        source_sheet=item.get("source_sheet"),
                    )
                )

            for item in references:
                entity_name = item.get("entity_name")
                entity_type = str(item.get("entity_type") or "asset")
                entity_id = item.get("entity_id")
                if entity_id is None and entity_name:
                    lookup = character_ids if entity_type == "character" else environment_ids
                    entity_id = lookup.get(str(entity_name).strip().lower())
                session.add(
                    BatchReferenceRow(
                        id=uuid.uuid4().hex[:12],
                        batch_id=batch_id,
                        entity_type=entity_type,
                        entity_name=entity_name,
                        entity_id=entity_id,
                        asset_id=str(item.get("asset_id")),
                        reference_type=item.get("reference_type"),
                        description=item.get("description"),
                    )
                )
        return scene_ids

    def set_asset_references(self, batch_id: str, asset_id: str, entities: list[dict]) -> None:
        """Attach a reference image to zero or more characters/environments."""
        with self._lock, self._factory.begin() as session:
            session.execute(
                delete(BatchReferenceRow).where(
                    BatchReferenceRow.batch_id == batch_id,
                    BatchReferenceRow.asset_id == asset_id,
                )
            )
            for item in entities:
                entity_type = str(item.get("entity_type") or "asset")
                name = item.get("entity_name")
                entity_id = item.get("entity_id")
                if entity_id is None and name:
                    model = (
                        BatchCharacterRow if entity_type == "character" else BatchEnvironmentRow
                    )
                    entity_id = session.scalar(
                        select(model.id).where(
                            model.batch_id == batch_id,
                            func.lower(model.name) == str(name).strip().lower(),
                        )
                    )
                session.add(
                    BatchReferenceRow(
                        id=uuid.uuid4().hex[:12],
                        batch_id=batch_id,
                        entity_type=entity_type,
                        entity_name=name,
                        entity_id=entity_id,
                        asset_id=asset_id,
                        reference_type=item.get("reference_type"),
                        description=item.get("description"),
                    )
                )

    def list_scenes(self, batch_id: str) -> list[BatchScene]:
        with self._factory() as session:
            rows = session.scalars(
                select(BatchSceneRow)
                .where(BatchSceneRow.batch_id == batch_id)
                .order_by(BatchSceneRow.scene_index, BatchSceneRow.seq)
            ).all()
            return [_scene(row) for row in rows]

    def get_scene(self, batch_id: str, scene_ref: str) -> BatchScene | None:
        with self._factory() as session:
            row = session.scalar(
                select(BatchSceneRow).where(
                    BatchSceneRow.batch_id == batch_id, BatchSceneRow.id == scene_ref
                )
            )
            if row is None:
                row = session.scalar(
                    select(BatchSceneRow).where(
                        BatchSceneRow.batch_id == batch_id,
                        BatchSceneRow.scene_key == scene_ref,
                    )
                )
            if row is None and scene_ref.isdigit():
                row = session.scalar(
                    select(BatchSceneRow).where(
                        BatchSceneRow.batch_id == batch_id,
                        BatchSceneRow.scene_index == int(scene_ref),
                    )
                )
            return _scene(row) if row else None

    def list_characters(self, batch_id: str) -> list[BatchCharacter]:
        with self._factory() as session:
            rows = session.scalars(
                select(BatchCharacterRow)
                .where(BatchCharacterRow.batch_id == batch_id)
                .order_by(BatchCharacterRow.name)
            ).all()
            return [_character(row) for row in rows]

    def list_environments(self, batch_id: str) -> list[BatchEnvironment]:
        with self._factory() as session:
            rows = session.scalars(
                select(BatchEnvironmentRow)
                .where(BatchEnvironmentRow.batch_id == batch_id)
                .order_by(BatchEnvironmentRow.name)
            ).all()
            return [_environment(row) for row in rows]

    def characters_for_scene(self, batch_id: str, scene: BatchScene) -> list[BatchCharacter]:
        names = {name.strip().lower() for name in scene.characters}
        characters = self.list_characters(batch_id)
        return [c for c in characters if c.name.strip().lower() in names]

    def environment_for_scene(
        self, batch_id: str, scene: BatchScene
    ) -> BatchEnvironment | None:
        targets: list[str] = []
        for value in (scene.environment_name, scene.location):
            target = (value or "").strip().lower()
            if target and target not in targets:
                targets.append(target)
        if not targets:
            return None
        environments = self.list_environments(batch_id)
        for target in targets:
            best: BatchEnvironment | None = None
            best_score = 0
            for environment in environments:
                name = environment.name.strip().lower()
                score = 0
                if name == target:
                    score = 100
                elif name and (name in target or target in name):
                    score = len(name)
                if score > best_score:
                    best = environment
                    best_score = score
            if best is not None:
                return best
        return None

    def shots_for_scene(self, batch_id: str, scene: BatchScene) -> list[BatchShot]:
        with self._factory() as session:
            rows = session.scalars(
                select(BatchShotRow)
                .where(
                    BatchShotRow.batch_id == batch_id,
                    (BatchShotRow.scene_id == scene.id)
                    | (BatchShotRow.scene_index == scene.scene_index),
                )
                .order_by(BatchShotRow.shot_index, BatchShotRow.seq)
            ).all()
            return [_shot(row) for row in rows]

    def references_for(self, batch_id: str, entity_type: str, name: str) -> list[BatchReference]:
        with self._factory() as session:
            rows = session.scalars(
                select(BatchReferenceRow)
                .where(
                    BatchReferenceRow.batch_id == batch_id,
                    BatchReferenceRow.entity_type == entity_type,
                    func.lower(BatchReferenceRow.entity_name) == name.strip().lower(),
                )
                .order_by(BatchReferenceRow.seq)
            ).all()
            return [_reference(row) for row in rows]

    def list_references(self, batch_id: str) -> list[BatchReference]:
        with self._factory() as session:
            rows = session.scalars(
                select(BatchReferenceRow)
                .where(BatchReferenceRow.batch_id == batch_id)
                .order_by(BatchReferenceRow.seq)
            ).all()
            return [_reference(row) for row in rows]

    def list_shots(self, batch_id: str) -> list[BatchShot]:
        with self._factory() as session:
            rows = session.scalars(
                select(BatchShotRow)
                .where(BatchShotRow.batch_id == batch_id)
                .order_by(BatchShotRow.scene_index, BatchShotRow.shot_index, BatchShotRow.seq)
            ).all()
            return [_shot(row) for row in rows]

    # --------------------------------------------------------------- evidence

    def clear_evidence(self, *, batch_id: str | None = None, asset_id: str | None = None) -> None:
        with self._lock, self._factory.begin() as session:
            statement = delete(BatchVisualEvidenceRow)
            if batch_id:
                statement = statement.where(BatchVisualEvidenceRow.batch_id == batch_id)
            if asset_id:
                statement = statement.where(BatchVisualEvidenceRow.asset_id == asset_id)
            session.execute(statement)

    def add_evidence(
        self,
        *,
        batch_id: str | None,
        scope: str,
        asset_id: str,
        processor: str,
        evidence_type: str,
        model_name: str | None = None,
        coordinates: dict | None = None,
        confidence: float | None = None,
        result: dict | None = None,
        duration_ms: int | None = None,
    ) -> BatchEvidence:
        record = BatchVisualEvidenceRow(
            id=uuid.uuid4().hex[:12],
            batch_id=batch_id,
            scope=scope,
            asset_id=asset_id,
            processor=processor,
            model_name=model_name,
            evidence_type=evidence_type,
            coordinates=json.dumps(coordinates) if coordinates else None,
            confidence=confidence,
            result_json=json.dumps(result or {}),
            duration_ms=duration_ms,
            created_at=_iso(_now()),
        )
        with self._lock, self._factory.begin() as session:
            session.add(record)
        return _evidence(record)

    def evidence_for_asset(self, asset_id: str) -> list[BatchEvidence]:
        with self._factory() as session:
            rows = session.scalars(
                select(BatchVisualEvidenceRow)
                .where(BatchVisualEvidenceRow.asset_id == asset_id)
                .order_by(BatchVisualEvidenceRow.seq)
            ).all()
            return [_evidence(row) for row in rows]

    def evidence_for_batch(self, batch_id: str) -> list[BatchEvidence]:
        with self._factory() as session:
            rows = session.scalars(
                select(BatchVisualEvidenceRow)
                .where(BatchVisualEvidenceRow.batch_id == batch_id)
                .order_by(BatchVisualEvidenceRow.asset_id, BatchVisualEvidenceRow.seq)
            ).all()
            return [_evidence(row) for row in rows]

    # ------------------------------------------------- query asset analyses

    def start_asset_analysis(self, session_id: str, asset_id: str) -> AssetAnalysis:
        moment = _now()
        with self._lock, self._factory.begin() as session:
            row = session.scalar(
                select(AssetAnalysisRow).where(
                    AssetAnalysisRow.session_id == session_id,
                    AssetAnalysisRow.asset_id == asset_id,
                )
            )
            if row is None:
                row = AssetAnalysisRow(
                    id=uuid.uuid4().hex[:12],
                    session_id=session_id,
                    asset_id=asset_id,
                    status="queued",
                    evidence_json=None,
                    error=None,
                    created_at=_iso(moment),
                    updated_at=_iso(moment),
                )
                session.add(row)
            else:
                row.status = "queued"
                row.error = None
                row.updated_at = _iso(moment)
            session.flush()
            return _analysis(row)

    def finish_asset_analysis(
        self,
        analysis_id: str,
        *,
        status: str,
        evidence: dict | None = None,
        error: str | None = None,
    ) -> None:
        with self._lock, self._factory.begin() as session:
            row = session.scalar(
                select(AssetAnalysisRow).where(AssetAnalysisRow.id == analysis_id)
            )
            if row is None:
                return
            row.status = status
            row.evidence_json = json.dumps(evidence) if evidence is not None else row.evidence_json
            row.error = error
            row.updated_at = _iso(_now())

    def get_asset_analysis(self, session_id: str, asset_id: str) -> AssetAnalysis | None:
        with self._factory() as session:
            row = session.scalar(
                select(AssetAnalysisRow).where(
                    AssetAnalysisRow.session_id == session_id,
                    AssetAnalysisRow.asset_id == asset_id,
                )
            )
            return _analysis(row) if row else None

    def list_asset_analyses(self, session_id: str) -> list[AssetAnalysis]:
        with self._factory() as session:
            rows = session.scalars(
                select(AssetAnalysisRow)
                .where(AssetAnalysisRow.session_id == session_id)
                .order_by(AssetAnalysisRow.seq)
            ).all()
            return [_analysis(row) for row in rows]

    def delete_asset_analyses(self, session_id: str) -> None:
        with self._lock, self._factory.begin() as session:
            session.execute(
                delete(AssetAnalysisRow).where(AssetAnalysisRow.session_id == session_id)
            )

    def delete_asset_analysis(self, session_id: str, asset_id: str) -> None:
        with self._lock, self._factory.begin() as session:
            session.execute(
                delete(AssetAnalysisRow).where(
                    AssetAnalysisRow.session_id == session_id,
                    AssetAnalysisRow.asset_id == asset_id,
                )
            )

    # ----------------------------------------------------- detection evidence

    def save_detection_run(self, prepared: dict) -> DetectionRunRecord:
        fields = dict(prepared.get("run") or {})
        objects = list(prepared.get("objects") or [])
        scope = fields.get("scope")
        session_id = fields.get("session_id")
        batch_id = fields.get("batch_id")
        asset_id = fields.get("asset_id")
        job_id = fields.get("job_id")
        job_attempt = fields.get("job_attempt")

        if scope == "query":
            if not session_id or batch_id is not None:
                raise ValueError("Query detection runs require session_id and no batch_id.")
        elif scope == "batch":
            if not batch_id or session_id is not None:
                raise ValueError("Batch detection runs require batch_id and no session_id.")
        else:
            raise ValueError("Detection run scope must be 'query' or 'batch'.")
        if not asset_id:
            raise ValueError("Detection run asset_id is required.")

        with self._lock, self._factory.begin() as session:
            if scope == "query":
                owned = session.scalar(
                    select(AssetRow.id).where(
                        AssetRow.id == asset_id, AssetRow.session_id == session_id
                    )
                )
                if owned is None:
                    raise ValueError("Asset does not belong to the specified session.")
            else:
                owned = session.scalar(
                    select(BatchAssetRow.id).where(
                        BatchAssetRow.id == asset_id, BatchAssetRow.batch_id == batch_id
                    )
                )
                if owned is None:
                    raise ValueError("Asset does not belong to the specified batch.")

            if job_id is not None and job_attempt is not None:
                existing = session.scalar(
                    select(DetectionRunRow).where(
                        DetectionRunRow.scope == scope,
                        DetectionRunRow.asset_id == asset_id,
                        DetectionRunRow.job_id == job_id,
                        DetectionRunRow.job_attempt == job_attempt,
                    )
                )
                if existing is not None:
                    if (
                        existing.session_id != session_id
                        or existing.batch_id != batch_id
                    ):
                        raise ValueError(
                            "Detection run attempt key belongs to another parent."
                        )
                    return run_record(existing)

            row = DetectionRunRow(**fields)
            session.add(row)
            session.flush()
            for item in objects:
                session.add(DetectionObjectRow(**item))
            session.flush()
            return run_record(row)

    def latest_detection_run(
        self,
        *,
        scope: str,
        asset_id: str,
        session_id: str | None = None,
        batch_id: str | None = None,
    ) -> DetectionRunRecord | None:
        with self._factory() as session:
            statement = select(DetectionRunRow).where(
                DetectionRunRow.scope == scope,
                DetectionRunRow.asset_id == asset_id,
            )
            if scope == "query":
                statement = statement.where(DetectionRunRow.session_id == session_id)
            else:
                statement = statement.where(DetectionRunRow.batch_id == batch_id)
            row = session.scalar(statement.order_by(DetectionRunRow.seq.desc()).limit(1))
            return run_record(row) if row else None

    def list_detection_runs(
        self,
        *,
        scope: str,
        asset_id: str,
        session_id: str | None = None,
        batch_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[DetectionRunRecord], int]:
        with self._factory() as session:
            conditions = [
                DetectionRunRow.scope == scope,
                DetectionRunRow.asset_id == asset_id,
            ]
            if scope == "query":
                conditions.append(DetectionRunRow.session_id == session_id)
            else:
                conditions.append(DetectionRunRow.batch_id == batch_id)
            total = (
                session.scalar(
                    select(func.count(DetectionRunRow.seq)).where(*conditions)
                )
                or 0
            )
            rows = session.scalars(
                select(DetectionRunRow)
                .where(*conditions)
                .order_by(DetectionRunRow.seq.desc())
                .limit(limit)
                .offset(offset)
            ).all()
            return [run_record(row) for row in rows], total

    def get_detection_run(
        self,
        run_id: str,
        *,
        scope: str,
        asset_id: str,
        session_id: str | None = None,
        batch_id: str | None = None,
    ) -> DetectionRunRecord | None:
        with self._factory() as session:
            conditions = [
                DetectionRunRow.id == run_id,
                DetectionRunRow.scope == scope,
                DetectionRunRow.asset_id == asset_id,
            ]
            if scope == "query":
                conditions.append(DetectionRunRow.session_id == session_id)
            else:
                conditions.append(DetectionRunRow.batch_id == batch_id)
            row = session.scalar(select(DetectionRunRow).where(*conditions))
            return run_record(row) if row else None

    def list_detection_objects(
        self,
        run: DetectionRunRecord | str,
        *,
        decision: str | None = None,
    ) -> list[DetectionObjectRecord]:
        if isinstance(run, DetectionRunRecord):
            run_info = run
        else:
            with self._factory() as session:
                row = session.scalar(
                    select(DetectionRunRow).where(DetectionRunRow.id == run)
                )
                if row is None:
                    return []
                run_info = run_record(row)
        with self._factory() as session:
            statement = select(DetectionObjectRow).where(
                DetectionObjectRow.detection_run_id == run_info.id
            )
            if decision:
                statement = statement.where(DetectionObjectRow.decision == decision)
            rows = session.scalars(
                statement.order_by(DetectionObjectRow.seq.asc())
            ).all()
            return [object_record(row, run_info) for row in rows]

    def delete_detection_runs(
        self,
        *,
        scope: str | None = None,
        session_id: str | None = None,
        batch_id: str | None = None,
        asset_id: str | None = None,
    ) -> int:
        with self._lock, self._factory.begin() as session:
            return _delete_detection_rows(
                session,
                scope=scope,
                session_id=session_id,
                batch_id=batch_id,
                asset_id=asset_id,
            )

    # ------------------------------------------------------------------- jobs

    def create_job(
        self,
        *,
        scope: str,
        stage: str,
        batch_id: str | None = None,
        asset_id: str | None = None,
        session_id: str | None = None,
    ) -> BatchJob:
        row = BatchJobRow(
            id=uuid.uuid4().hex[:12],
            batch_id=batch_id,
            asset_id=asset_id,
            scope=scope,
            session_id=session_id,
            stage=stage,
            status="queued",
            attempts=0,
            created_at=_iso(_now()),
        )
        with self._lock, self._factory.begin() as session:
            session.add(row)
        return _job(row)

    def get_job(self, job_id: str) -> BatchJob | None:
        with self._factory() as session:
            row = session.scalar(select(BatchJobRow).where(BatchJobRow.id == job_id))
            return _job(row) if row else None

    def list_jobs(
        self,
        *,
        batch_id: str | None = None,
        session_id: str | None = None,
        limit: int = 100,
    ) -> list[BatchJob]:
        with self._factory() as session:
            statement = select(BatchJobRow).order_by(BatchJobRow.seq.desc()).limit(limit)
            if batch_id:
                statement = statement.where(BatchJobRow.batch_id == batch_id)
            if session_id:
                statement = statement.where(BatchJobRow.session_id == session_id)
            rows = session.scalars(statement).all()
            return [_job(row) for row in rows]

    def job_payload(self, job_id: str) -> dict | None:
        with self._factory() as session:
            row = session.scalar(select(BatchJobRow).where(BatchJobRow.id == job_id))
            if row is None:
                return None
            return {
                "id": row.id,
                "batch_id": row.batch_id,
                "asset_id": row.asset_id,
                "scope": row.scope,
                "session_id": row.session_id,
                "stage": row.stage,
                "status": row.status,
            }

    def mark_job_running(self, job_id: str) -> None:
        with self._lock, self._factory.begin() as session:
            row = session.scalar(select(BatchJobRow).where(BatchJobRow.id == job_id))
            if row is None:
                return
            row.status = "processing"
            row.attempts = (row.attempts or 0) + 1
            row.started_at = _iso(_now())
            row.error = None

    def finish_job(
        self,
        job_id: str,
        *,
        status: str,
        result: dict | None = None,
        error: str | None = None,
        duration_ms: int | None = None,
    ) -> None:
        with self._lock, self._factory.begin() as session:
            row = session.scalar(select(BatchJobRow).where(BatchJobRow.id == job_id))
            if row is None:
                return
            row.status = status
            row.result_json = json.dumps(result) if result is not None else row.result_json
            row.error = error
            row.finished_at = _iso(_now())
            row.duration_ms = duration_ms

    def queue_job_again(self, job_id: str) -> bool:
        with self._lock, self._factory.begin() as session:
            row = session.scalar(select(BatchJobRow).where(BatchJobRow.id == job_id))
            if row is None:
                return False
            row.status = "queued"
            row.error = None
            row.started_at = None
            row.finished_at = None
            row.duration_ms = None
            return True

    def has_running_job(self, batch_id: str) -> bool:
        with self._factory() as session:
            count = session.scalar(
                select(func.count(BatchJobRow.seq)).where(
                    BatchJobRow.batch_id == batch_id,
                    BatchJobRow.status.in_(RUNNING),
                )
            )
            return bool(count)

    # ---------------------------------------------------------------- prompts

    def add_prompt(
        self,
        batch_id: str,
        *,
        scene_id: str | None,
        scene_index: int | None,
        request_text: str,
        status: str,
        output_text: str,
        meta: dict | None = None,
    ) -> BatchPrompt:
        row = BatchPromptRow(
            id=uuid.uuid4().hex[:12],
            batch_id=batch_id,
            scene_id=scene_id,
            scene_index=scene_index,
            request_text=request_text,
            status=status,
            output_text=output_text,
            meta_json=json.dumps(meta) if meta else None,
            created_at=_iso(_now()),
        )
        moment = _now()
        with self._lock, self._factory.begin() as session:
            session.add(row)
            batch_row = session.get(BatchRow, batch_id)
            if batch_row is not None:
                batch_row.updated_at = _iso(moment)
        return _prompt(row)

    def list_prompts(self, batch_id: str, limit: int = 50) -> list[BatchPrompt]:
        with self._factory() as session:
            rows = session.scalars(
                select(BatchPromptRow)
                .where(BatchPromptRow.batch_id == batch_id)
                .order_by(BatchPromptRow.seq.desc())
                .limit(limit)
            ).all()
            return [_prompt(row) for row in rows]

    def get_prompt(self, batch_id: str, prompt_id: str) -> BatchPrompt | None:
        with self._factory() as session:
            row = session.scalar(
                select(BatchPromptRow).where(
                    BatchPromptRow.batch_id == batch_id,
                    BatchPromptRow.id == prompt_id,
                )
            )
            return _prompt(row) if row else None

    # --------------------------------------------------------------- messages

    def append_message(
        self,
        state: BatchState,
        *,
        role: str,
        text: str,
        prompt_id: str | None = None,
    ) -> BatchMessage:
        moment = _now()
        record = BatchMessage(
            id=uuid.uuid4().hex[:12],
            role=role,
            text=text,
            created_at=moment,
            prompt_id=prompt_id,
        )
        with self._lock, self._factory.begin() as session:
            session.add(
                BatchMessageRow(
                    id=record.id,
                    batch_id=state.id,
                    role=record.role,
                    text=record.text,
                    created_at=_iso(moment),
                    prompt_id=record.prompt_id,
                )
            )
            row = session.get(BatchRow, state.id)
            if row is not None:
                row.updated_at = _iso(moment)
        state.messages.append(record)
        state.updated_at = moment
        return record
