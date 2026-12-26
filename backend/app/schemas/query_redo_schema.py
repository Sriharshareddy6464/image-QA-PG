from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class QueryRedoTake(BaseModel):
    take: int
    id: str
    name: str
    size_bytes: int
    mime_type: str
    created_at: datetime
    url: str


class QueryRedoPrompt(BaseModel):
    id: str
    code: str
    mode: Literal["individual", "batch"]
    file_ids: list[str]
    master_id: str | None
    text: str
    created_at: datetime
    updated_at: datetime
    takes: list[QueryRedoTake]


class QueryRedoPromptCreate(BaseModel):
    mode: Literal["individual", "batch"]
    file_ids: list[str] = Field(min_length=1, max_length=200)
    instruction: str | None = Field(default=None, max_length=2000)


class QueryRedoPromptUpdate(BaseModel):
    text: str = Field(max_length=4000)


class QueryRedoPromptList(BaseModel):
    items: list[QueryRedoPrompt]


class QueryRedoTakeRejected(BaseModel):
    name: str
    reason: str


class QueryRedoTakeUploadResult(BaseModel):
    prompt: QueryRedoPrompt
    added: list[QueryRedoTake]
    rejected: list[QueryRedoTakeRejected]
