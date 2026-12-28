from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class QueryRunCreate(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class QueryRunResultUpdate(BaseModel):
    verdict: Literal["correct", "wrong", "redo"] | None = None
    reason: str | None = Field(default=None, max_length=1000)
    master_id: str | None = Field(default=None, max_length=64)


class QueryRunDetection(BaseModel):
    label: str
    score: float
    box: list[float]


class QueryRunExpected(BaseModel):
    people: list[str]
    count: int | None = None


class QueryRunSorterHint(BaseModel):
    master_id: str
    status: Literal["sorted", "unsure", "no_match"]


class QueryRunResult(BaseModel):
    file_id: str
    status: Literal["waiting", "done", "failed"]
    error: str | None
    width: int | None
    height: int | None
    detections: list[QueryRunDetection]
    master_id: str | None
    sort_status: Literal["sorted", "unsure", "no_match"] | None
    sort_reason: str | None = None
    master_source: Literal["user", "sheet", "sorter"] | None = None
    sorter_hint: QueryRunSorterHint | None = None
    expected: QueryRunExpected | None = None
    people_found: int | None = None
    not_detected: list[str] | None
    verdict: Literal["correct", "wrong", "redo"] | None
    reason: str | None


class QueryRun(BaseModel):
    id: str
    session_id: str
    note: str | None
    status: Literal["queued", "running", "done", "failed"]
    total: int
    done: int
    error: str | None
    created_at: datetime
    finished_at: datetime | None
    results: list[QueryRunResult]
