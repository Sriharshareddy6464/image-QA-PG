from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.qa_schema import QA_RESPONSE_SCHEMA, QAReport

AssetRole = Literal["character", "environment", "mastershot", "generated"]


class ImageAsset(BaseModel):
    id: str
    role: AssetRole
    filename: str
    mime_type: str
    size_bytes: int
    created_at: datetime


class ChatMessage(BaseModel):
    id: str
    role: Literal["user", "assistant"]
    text: str
    created_at: datetime
    asset_ids: list[str] = Field(default_factory=list)
    report: QAReport | None = None
    corrected_prompt: str | None = None


class SessionSummary(BaseModel):
    session_id: str
    created_at: datetime
    updated_at: datetime
    original_prompt: str
    assets: list[ImageAsset]
    messages: list[ChatMessage]


class SessionListItem(BaseModel):
    session_id: str
    title: str
    created_at: datetime
    updated_at: datetime
    asset_count: int
    message_count: int
    report_count: int
    latest_message: str | None = None


class SessionListResponse(BaseModel):
    items: list[SessionListItem]
    total: int


class SessionReportItem(BaseModel):
    message_id: str
    created_at: datetime
    report: QAReport


class PromptUpdate(BaseModel):
    original_prompt: str = Field(max_length=8000)


class MessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    asset_ids: list[str] = Field(default_factory=list)


class MessageExchange(BaseModel):
    user_message: ChatMessage
    assistant_message: ChatMessage


class ChatAnswer(BaseModel):
    reply: str = Field(min_length=1)
    report: QAReport | None = None
    corrected_prompt: str | None = None


CHAT_RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "reply": {"type": "STRING"},
        "report": {
            "type": "OBJECT",
            "nullable": True,
            "properties": QA_RESPONSE_SCHEMA["properties"],
            "required": QA_RESPONSE_SCHEMA["required"],
        },
        "corrected_prompt": {"type": "STRING", "nullable": True},
    },
    "required": ["reply"],
    "propertyOrdering": ["reply", "report", "corrected_prompt"],
}
