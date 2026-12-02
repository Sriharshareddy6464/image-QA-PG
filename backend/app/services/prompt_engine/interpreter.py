"""Deterministic natural-language intent interpretation for Batch chat.

An optional text model may improve interpretation elsewhere, but this module
never needs an API key. Scene resolution and entity lookup always happen in
Python against the database.
"""

import re
from dataclasses import dataclass

SCENE_PATTERNS = (
    re.compile(r"\bscene\s*(?:no\.?|number|id|#)?\s*[:=]?\s*([0-9]{1,4})\b", re.I),
    re.compile(r"\bscene\s*[-_]\s*([0-9]{1,4})\b", re.I),
    re.compile(r"\bS\s*([0-9]{1,4})\b"),
    re.compile(r"\bscene\s+([A-Za-z0-9][A-Za-z0-9_-]{0,20})\b", re.I),
)
PROMPT_WORDS = re.compile(
    r"\b(prompt|prompts|generate|production shot|batch output|shot list|write)\b", re.I
)
LIST_WORDS = re.compile(r"\b(list|show|which|what|available|scenes)\b", re.I)


@dataclass
class BatchIntent:
    intent: str
    scene_ref: str | None = None
    include_environment: bool = True
    include_characters: bool = True
    raw: str = ""


def interpret(message: str) -> BatchIntent:
    text = " ".join((message or "").split())
    scene_ref = _scene_ref(text)
    if PROMPT_WORDS.search(text) and not re.search(r"\bscene list\b", text, re.I):
        return BatchIntent(
            intent="generate_batch_prompt",
            scene_ref=scene_ref,
            include_environment="environment" not in text.lower()
            or "include environment" in text.lower(),
            include_characters="characters" not in text.lower()
            or "include characters" in text.lower(),
            raw=text,
        )
    if LIST_WORDS.search(text) and re.search(r"\bscenes?\b", text, re.I):
        return BatchIntent(intent="list_scenes", scene_ref=scene_ref, raw=text)
    if scene_ref:
        return BatchIntent(intent="scene_summary", scene_ref=scene_ref, raw=text)
    return BatchIntent(intent="batch_summary", raw=text)


def _scene_ref(text: str) -> str | None:
    for pattern in SCENE_PATTERNS:
        match = pattern.search(text)
        if match:
            value = match.group(1).strip(" .,#")
            if value and value.lower() not in {"and", "for", "with", "its", "the"}:
                return value
    return None
