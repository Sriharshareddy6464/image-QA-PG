from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ProcessingStatus = Literal["ready", "failed", "unsupported"]


class ProjectFile(BaseModel):
    id: str
    category: str
    original_filename: str
    mime_type: str
    size_bytes: int
    uploaded_at: datetime
    processing_status: ProcessingStatus
    error: str | None = None
    extracted_chars: int = 0
    document_meta: dict | None = None


class ProjectMessage(BaseModel):
    id: str
    role: Literal["user", "assistant"]
    text: str
    created_at: datetime


class ProjectDetail(BaseModel):
    project_id: str
    title: str
    created_at: datetime
    updated_at: datetime
    files: list[ProjectFile]
    messages: list[ProjectMessage]


class ProjectListItem(BaseModel):
    project_id: str
    title: str
    created_at: datetime
    updated_at: datetime
    file_count: int
    ready_file_count: int = 0
    message_count: int
    latest_message: str | None = None


class ProjectListResponse(BaseModel):
    items: list[ProjectListItem]
    total: int


class ProjectMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class ProjectMessageExchange(BaseModel):
    user_message: ProjectMessage
    assistant_message: ProjectMessage


class ProjectChatAnswer(BaseModel):
    reply: str = Field(min_length=1)


PROJECT_CHAT_SCHEMA = {
    "type": "OBJECT",
    "properties": {"reply": {"type": "STRING"}},
    "required": ["reply"],
    "propertyOrdering": ["reply"],
}
