from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ProcessingStatus = Literal[
    "uploaded",
    "queued",
    "processing",
    "ready",
    "failed",
    "unsupported",
    "needs_review",
]
PromptStatus = Literal["PASS", "WARNING", "NEEDS_REVIEW", "BLOCKED"]


class BatchAsset(BaseModel):
    id: str
    category: str
    kind: str
    original_filename: str
    mime_type: str
    size_bytes: int
    uploaded_at: datetime
    processing_status: ProcessingStatus
    is_active: bool = True
    error: str | None = None
    extracted_chars: int = 0
    document_meta: dict | None = None


class BatchMessage(BaseModel):
    id: str
    role: Literal["user", "assistant"]
    text: str
    created_at: datetime
    prompt_id: str | None = None


class BatchScene(BaseModel):
    id: str
    scene_index: int
    scene_key: str | None = None
    scene_heading: str | None = None
    location: str | None = None
    time_of_day: str | None = None
    description: str | None = None
    environment_name: str | None = None
    characters: list[str] = Field(default_factory=list)
    source_asset_id: str | None = None
    source_reference: str | None = None
    source_kind: str | None = None


class BatchCharacter(BaseModel):
    id: str
    name: str
    description: str | None = None
    appearance: str | None = None
    costume: str | None = None
    accessories: str | None = None
    continuity_rules: str | None = None
    source_reference: str | None = None


class BatchEnvironment(BaseModel):
    id: str
    name: str
    description: str | None = None
    layout: str | None = None
    lighting: str | None = None
    atmosphere: str | None = None
    continuity_rules: str | None = None
    source_reference: str | None = None


class BatchShot(BaseModel):
    id: str
    scene_id: str | None = None
    scene_index: int | None = None
    shot_key: str | None = None
    shot_index: int
    shot_type: str | None = None
    camera_angle: str | None = None
    camera_position: str | None = None
    camera_movement: str | None = None
    framing: str | None = None
    composition: str | None = None
    action: str | None = None
    characters: str | None = None
    prompt_text: str | None = None
    source_row: int | None = None
    source_sheet: str | None = None


class BatchReference(BaseModel):
    id: str
    entity_type: str
    entity_name: str | None = None
    entity_id: str | None = None
    asset_id: str
    reference_type: str | None = None
    description: str | None = None


class BatchJob(BaseModel):
    id: str
    batch_id: str | None = None
    asset_id: str | None = None
    scope: Literal["batch", "query"]
    stage: str
    status: Literal["queued", "processing", "ready", "failed"]
    attempts: int
    error: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_ms: int | None = None
    result: dict | None = None


class BatchPrompt(BaseModel):
    id: str
    scene_id: str | None = None
    scene_index: int | None = None
    request_text: str = ""
    status: PromptStatus
    output_text: str
    meta: dict | None = None
    created_at: datetime


class SceneDetail(BaseModel):
    scene: BatchScene
    characters: list[BatchCharacter]
    environment: BatchEnvironment | None = None
    shots: list[BatchShot]
    references: list[BatchReference] = Field(default_factory=list)
    conflicts: list[dict] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    status: PromptStatus = "PASS"


class BatchDetail(BaseModel):
    batch_id: str
    title: str
    created_at: datetime
    updated_at: datetime
    status: str
    assets: list[BatchAsset]
    messages: list[BatchMessage]
    scene_count: int = 0
    prompt_count: int = 0
    conflicts: list[dict] = Field(default_factory=list)


class BatchListItem(BaseModel):
    batch_id: str
    title: str
    created_at: datetime
    updated_at: datetime
    status: str
    asset_count: int
    scene_count: int
    message_count: int
    prompt_count: int
    latest_message: str | None = None


class BatchListResponse(BaseModel):
    items: list[BatchListItem]
    total: int


class BatchPromptRequest(BaseModel):
    request: str = Field(default="", max_length=4000)


class BatchMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class BatchMessageExchange(BaseModel):
    user_message: BatchMessage
    assistant_message: BatchMessage
    prompt: BatchPrompt | None = None


class AssetAnalysisRecord(BaseModel):
    id: str
    asset_id: str
    status: Literal["queued", "processing", "ready", "failed"]
    evidence: dict | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime


class AssetAnalysisList(BaseModel):
    items: list[AssetAnalysisRecord]
