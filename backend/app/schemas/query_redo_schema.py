from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.query_run_schema import QueryRunDetection


class QueryRedoVersion(BaseModel):
    for_take: int
    text: str
    created_at: datetime


class QueryRedoTake(BaseModel):
    take: int
    id: str
    name: str
    size_bytes: int
    mime_type: str
    created_at: datetime
    url: str
    check_status: Literal["none", "waiting", "done", "failed"] = "none"
    error: str | None = None
    width: int | None = None
    height: int | None = None
    detections: list[QueryRunDetection] = Field(default_factory=list)
    master_id: str | None = None
    sort_status: Literal["sorted", "unsure", "no_match"] | None = None
    sort_reason: str | None = None
    verdict: Literal["correct", "wrong", "redo"] | None = None
    reason: str | None = None


class QueryRedoPrompt(BaseModel):
    id: str
    code: str
    mode: Literal["individual", "batch"]
    file_ids: list[str]
    master_id: str | None
    text: str
    versions: list[QueryRedoVersion] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    takes: list[QueryRedoTake]


class QueryRedoPromptCreate(BaseModel):
    mode: Literal["individual", "batch"]
    file_ids: list[str] = Field(min_length=1, max_length=200)
    instruction: str | None = Field(default=None, max_length=2000)


class QueryRedoPromptUpdate(BaseModel):
    text: str = Field(max_length=4000)


class QueryRedoTakeUpdate(BaseModel):
    verdict: Literal["correct", "wrong", "redo"] | None = None
    reason: str | None = Field(default=None, max_length=1000)


class QueryRedoNextCreate(BaseModel):
    instruction: str | None = Field(default=None, max_length=2000)


class QueryRedoPromptList(BaseModel):
    items: list[QueryRedoPrompt]


class QueryRedoTakeRejected(BaseModel):
    name: str
    reason: str


class QueryRedoTakeUploadResult(BaseModel):
    prompt: QueryRedoPrompt
    added: list[QueryRedoTake]
    rejected: list[QueryRedoTakeRejected]
