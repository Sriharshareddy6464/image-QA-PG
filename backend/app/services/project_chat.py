from app.config import (
    CHAT_HISTORY_MESSAGES,
    DOC_CONTEXT_CHAR_CAP,
    DOC_EXCERPT_CHAR_CAP,
)
from app.schemas.project_schema import (
    PROJECT_CHAT_SCHEMA,
    ProjectChatAnswer,
    ProjectMessage,
    ProjectMessageExchange,
)
from app.services import prompt_builder, vision
from app.services.projects import ProjectState, ProjectStore
from app.services.vision import VisionNotConfiguredError, _generate_json, _parse

STATUS_NOTE = {
    "ready": "readable",
    "failed": "not readable",
    "unsupported": "unsupported format",
}


def _excerpt(record, budget: int) -> tuple[str, bool]:
    text = record.extracted_text or ""
    cap = min(DOC_EXCERPT_CHAR_CAP, budget)
    if cap <= 0:
        return "", True
    if len(text) <= cap:
        return text, False
    return text[:cap], True


def _context_block(state: ProjectState) -> str:
    budget = DOC_CONTEXT_CHAR_CAP
    sections = [
        "PROJECT SESSION CONTEXT",
        f"Project id: {state.id}",
        f"Production files in this project: {len(state.files)}",
    ]
    if not state.files:
        sections.append(
            "No production documents are uploaded yet. Tell the user which document "
            "would answer their question instead of inventing production data."
        )
        return "\n".join(sections)

    for record in state.files:
        label = record.category.upper()
        header = (
            f"\n[{label}] {record.original_filename} — {record.mime_type}, "
            f"{record.size_bytes} bytes, status: {STATUS_NOTE.get(record.processing_status, record.processing_status)}"
        )
        sections.append(header)
        if record.processing_status != "ready" or not record.extracted_text:
            detail = f" ({record.error})" if record.error else ""
            sections.append(
                f"The assistant could not read this file{detail}. Do not claim to have read it."
            )
            continue
        if budget <= 0:
            sections.append(
                "This document is omitted because the context budget is exhausted. "
                "Disclose that omission if it matters."
            )
            continue
        excerpt, truncated = _excerpt(record, budget)
        budget -= len(excerpt)
        sections.append(f"--- BEGIN {label}: {record.original_filename} ---")
        sections.append(excerpt)
        if truncated:
            sections.append(
                f"[excerpt truncated: showing {len(excerpt)} of {len(record.extracted_text)} "
                "characters. Ask about a specific scene or shot to narrow retrieval.]"
            )
        sections.append(f"--- END {label} ---")

    return "\n".join(sections)


def _history(state: ProjectState) -> list[dict]:
    recent = state.messages[-CHAT_HISTORY_MESSAGES:]
    while recent and recent[0].role != "user":
        recent = recent[1:]
    return [
        {
            "role": "user" if message.role == "user" else "model",
            "parts": [{"text": message.text}],
        }
        for message in recent
    ]


async def reply(
    store: ProjectStore, state: ProjectState, message: str
) -> ProjectMessageExchange:
    if not vision.is_configured():
        raise VisionNotConfiguredError

    parts = [
        {"text": _context_block(state)},
        {"text": f"USER MESSAGE:\n{message}"},
    ]
    text = await _generate_json(
        parts,
        PROJECT_CHAT_SCHEMA,
        "project conversation",
        system_instruction=prompt_builder.project_chat_instructions(),
        history=_history(state),
    )
    answer = _parse(text, ProjectChatAnswer, "project conversation")

    user_message = store.append_message(state, role="user", text=message)
    assistant_message = store.append_message(state, role="assistant", text=answer.reply)
    return ProjectMessageExchange(
        user_message=ProjectMessage(
            id=user_message.id,
            role=user_message.role,
            text=user_message.text,
            created_at=user_message.created_at,
        ),
        assistant_message=ProjectMessage(
            id=assistant_message.id,
            role=assistant_message.role,
            text=assistant_message.text,
            created_at=assistant_message.created_at,
        ),
    )
