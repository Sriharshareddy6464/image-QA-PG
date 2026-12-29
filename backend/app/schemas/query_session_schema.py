from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class QuerySessionFile(BaseModel):
    id: str
    name: str
    kind: Literal["master", "shot", "sheet", "master_sheet"]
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
    master_sheet: QuerySessionFile | None = None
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


class QuerySheetAdded(BaseModel):
    file: QuerySessionFile
    type: Literal["master", "production"]


class QuerySheetsUploadResult(BaseModel):
    session: QuerySession
    added: list[QuerySheetAdded]
    rejected: list[dict[str, str]]


class QueryPlanScene(BaseModel):
    scene: int
    prompt: str | None
    people: list[str]
    people_count: int | None
    master_id: str | None


class QueryPlanShot(BaseModel):
    number: int
    scene: int | None
    type: str | None
    is_insert: bool
    reuse_of: int | None
    people: list[str]
    line: str | None
    camera_prompt: str | None
    file_id: str | None
    suggested_file_id: str | None


class QueryPlanCounts(BaseModel):
    total: int
    new: int
    reuse: int
    inserts: int
    linked: int
    missing: int


class QueryPlanProblem(BaseModel):
    sheet: str
    row: int | None
    text: str


class QueryPlan(BaseModel):
    masters: list[QueryPlanScene]
    shots: list[QueryPlanShot]
    counts: QueryPlanCounts
    problems: list[QueryPlanProblem]


class QueryPlanSceneUpdate(BaseModel):
    master_id: str | None = Field(default=None, max_length=64)


class QueryPlanShotUpdate(BaseModel):
    file_id: str | None = Field(default=None, max_length=64)
