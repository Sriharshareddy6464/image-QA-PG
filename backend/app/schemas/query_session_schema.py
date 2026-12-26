from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class QuerySessionFile(BaseModel):
    id: str
    name: str
    kind: Literal["master", "shot", "sheet"]
    size_bytes: int
    mime_type: str
    created_at: datetime
    url: str


class QuerySession(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    master_shots: list[QuerySessionFile]
    shot_sheet: QuerySessionFile | None
    shots: list[QuerySessionFile]


class QuerySessionListItem(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    master_count: int
    shot_count: int


class QuerySessionList(BaseModel):
    items: list[QuerySessionListItem]
    total: int


class QuerySessionCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)

    @field_validator("title")
    @classmethod
    def trim_title(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class QuerySessionRename(BaseModel):
    title: str = Field(min_length=1, max_length=200)

    @field_validator("title")
    @classmethod
    def trim_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("title must not be empty")
        if len(value) > 200:
            raise ValueError("title must be at most 200 characters")
        return value


class QuerySessionUploadResult(BaseModel):
    session: QuerySession
    added: list[QuerySessionFile]
    rejected: list[dict[str, str]]
