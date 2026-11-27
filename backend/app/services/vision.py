import asyncio
import base64
import json
import logging

import httpx
from pydantic import BaseModel, ValidationError

from app.config import GEMINI_API_BASE, GEMINI_API_KEY, GEMINI_MODEL, GEMINI_TIMEOUT_SECONDS
from app.schemas.qa_schema import (
    EXTRACTION_RESPONSE_SCHEMA,
    QA_RESPONSE_SCHEMA,
    ExtractedRequirements,
    QAReport,
)
from app.services import prompt_builder

logger = logging.getLogger("imgqa.vision")


class VisionNotConfiguredError(Exception):
    pass


class VisionError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def is_configured() -> bool:
    return bool(GEMINI_API_KEY)


async def analyze_production(
    images: dict[str, tuple[bytes, str]], original_prompt: str
) -> QAReport:
    if not is_configured():
        raise VisionNotConfiguredError

    requirements = await _extract_requirements(images, original_prompt)
    return await _evaluate_output(images["generated_image"], requirements, original_prompt)


async def _extract_requirements(
    images: dict[str, tuple[bytes, str]], original_prompt: str
) -> ExtractedRequirements:
    parts = [{"text": prompt_builder.build_extraction_prompt(original_prompt)}]
    for field in ("character_reference", "environment_reference", "mastershot_reference"):
        data, mime_type = images[field]
        parts.append(_inline_image(data, mime_type))

    text = await _generate_json(parts, EXTRACTION_RESPONSE_SCHEMA, "requirements extraction")
    return _parse(text, ExtractedRequirements, "requirements extraction")


async def _evaluate_output(
    generated: tuple[bytes, str],
    requirements: ExtractedRequirements,
    original_prompt: str,
) -> QAReport:
    requirements_json = requirements.model_dump_json()
    parts = [
        {"text": prompt_builder.build_evaluation_prompt(requirements_json, original_prompt)},
        _inline_image(*generated),
    ]

    text = await _generate_json(parts, QA_RESPONSE_SCHEMA, "output evaluation")
    return _parse(text, QAReport, "output evaluation")


def _inline_image(data: bytes, mime_type: str) -> dict:
    return {
        "inlineData": {
            "mimeType": mime_type,
            "data": base64.b64encode(data).decode("ascii"),
        }
    }


async def _generate_json(
    parts: list[dict],
    response_schema: dict,
    stage: str,
    *,
    system_instruction: str | None = None,
    history: list[dict] | None = None,
) -> str:
    contents = [*(history or []), {"role": "user", "parts": parts}]
    payload = {
        "systemInstruction": {
            "parts": [{"text": system_instruction or prompt_builder.master_instructions()}]
        },
        "contents": contents,
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": response_schema,
            "temperature": 0.2,
            "maxOutputTokens": 8192,
        },
    }
    url = f"{GEMINI_API_BASE}/v1beta/models/{GEMINI_MODEL}:generateContent"

    response = None
    for attempt in range(2):
        try:
            # trust_env=False: Windows NO_PROXY values like "[::1]" crash httpx URL parsing.
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(GEMINI_TIMEOUT_SECONDS, connect=10.0),
                trust_env=False,
            ) as client:
                response = await client.post(
                    url,
                    headers={"x-goog-api-key": GEMINI_API_KEY},
                    json=payload,
                )
        except httpx.TimeoutException:
            raise VisionError(f"Gemini timed out during {stage}. Try again.", 504)
        except httpx.HTTPError:
            raise VisionError("Could not reach the Gemini API.", 502)

        if response.status_code in (429, 503) and attempt == 0:
            logger.info("gemini stage=%s status=%s retrying", stage, response.status_code)
            await asyncio.sleep(2)
            continue
        break

    if response.status_code != 200:
        raise VisionError(_api_error_message(response, stage), _api_error_status(response))

    return _extract_text(response, stage)


def _extract_text(response: httpx.Response, stage: str) -> str:
    try:
        body = response.json()
    except json.JSONDecodeError:
        raise VisionError(f"Gemini returned an unreadable response during {stage}.")

    block_reason = body.get("promptFeedback", {}).get("blockReason")
    if block_reason:
        raise VisionError(f"Gemini refused the request ({block_reason}).", 422)

    candidates = body.get("candidates") or []
    if not candidates:
        raise VisionError(f"Gemini returned no output during {stage}.")

    candidate = candidates[0]
    finish_reason = candidate.get("finishReason")
    if finish_reason not in (None, "STOP"):
        logger.warning("gemini stage=%s finish=%s", stage, finish_reason)
        raise VisionError(
            f"Gemini stopped early during {stage} ({finish_reason}). Try again.", 502
        )

    parts = candidate.get("content", {}).get("parts", [])
    text = "".join(
        part["text"] for part in parts if part.get("text") and not part.get("thought")
    ).strip()
    if not text:
        raise VisionError(f"Gemini returned no text during {stage}.")

    usage = body.get("usageMetadata", {})
    logger.info(
        "gemini stage=%s model=%s tokens=%s",
        stage,
        GEMINI_MODEL,
        usage.get("totalTokenCount"),
    )
    return text


def _parse(text: str, model: type[BaseModel], stage: str) -> BaseModel:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0].strip()

    try:
        return model.model_validate_json(cleaned)
    except ValidationError as exc:
        first = exc.errors()[0]
        location = ".".join(str(part) for part in first["loc"]) or "root"
        logger.warning("invalid gemini output stage=%s error=%s", stage, exc)
        raise VisionError(
            f"Gemini returned an invalid {stage} structure ({location}: {first['msg']})."
        )


def _api_error_status(response: httpx.Response) -> int:
    if response.status_code in (401, 403):
        return 502
    if response.status_code == 429:
        return 429
    return 502


def _api_error_message(response: httpx.Response, stage: str) -> str:
    if response.status_code in (401, 403):
        return "Gemini rejected the API key. Check GEMINI_API_KEY."
    if response.status_code == 429:
        return "Gemini rate limit reached. Wait a moment and try again."
    if response.status_code == 404:
        return f"Gemini model '{GEMINI_MODEL}' was not found. Check GEMINI_MODEL."
    if response.status_code == 400:
        return f"Gemini rejected the request during {stage}. Check the model configuration."

    detail = ""
    try:
        detail = response.json().get("error", {}).get("message", "")
    except (json.JSONDecodeError, AttributeError):
        pass
    suffix = f" ({detail[:160]})" if detail else ""
    return f"Gemini request failed during {stage} with status {response.status_code}{suffix}"
