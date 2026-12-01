from functools import lru_cache

from app.config import BACKEND_DIR

INSTRUCTIONS_PATH = BACKEND_DIR / "app" / "prompts" / "qa_instructions.txt"
CHAT_INSTRUCTIONS_PATH = BACKEND_DIR / "app" / "prompts" / "chat_instructions.txt"
PROJECT_CHAT_INSTRUCTIONS_PATH = BACKEND_DIR / "app" / "prompts" / "project_chat_instructions.txt"


@lru_cache(maxsize=1)
def master_instructions() -> str:
    return INSTRUCTIONS_PATH.read_text(encoding="utf-8").strip()


@lru_cache(maxsize=1)
def chat_instructions() -> str:
    return CHAT_INSTRUCTIONS_PATH.read_text(encoding="utf-8").strip()


@lru_cache(maxsize=1)
def project_chat_instructions() -> str:
    return PROJECT_CHAT_INSTRUCTIONS_PATH.read_text(encoding="utf-8").strip()


def build_extraction_prompt(original_prompt: str) -> str:
    return f"""STAGE A — EXTRACT PRODUCTION REQUIREMENTS

The three images that follow are, in order:
1. Character reference sheet
2. Environment reference sheet
3. Mastershot reference

Derive the production requirements the generated frame must satisfy.
Each requirement must be concrete and visually checkable, not vague.
Cover identity, wardrobe, props, set layout, lighting, shot type, camera
angle, framing, subject position, action and style where they apply.
Every requirement's source is the reference that governs it.

ORIGINAL GENERATION PROMPT:
{original_prompt.strip()}

Return JSON with "summary" and "requirements" (area, requirement, source)."""


def build_evaluation_prompt(requirements_json: str, original_prompt: str) -> str:
    return f"""STAGE B — EVALUATE THE GENERATED IMAGE

The image that follows is the generated production image being evaluated.

Compare it requirement by requirement with the extracted production
requirements below. Return one check per requirement. Set "item" to a
short label of 2-5 words (for example "Outfit" or "Camera framing") and
put the full requirement in "expected". Judge only what is visible;
hidden or out-of-frame elements are "inconclusive", not failures.
Detect unrequested elements as category "prompt" or "other".

EXTRACTED REQUIREMENTS:
{requirements_json}

ORIGINAL GENERATION PROMPT (for scene intent and style):
{original_prompt.strip()}

Return JSON with "status", "summary", "checks", "correction_strategy"
and "corrected_prompt"."""
