"""Optional text-model adapter.

The application never requires this provider for structured operations. It is
used only to phrase conversational answers over facts that Python and the
database already resolved.
"""

import json

import httpx

from app.config import GEMINI_API_BASE, GEMINI_API_KEY, GEMINI_MODEL, GEMINI_TIMEOUT_SECONDS


class TextModelProvider:
    async def interpret_request(self, messages: list[dict]) -> str | None:
        raise NotImplementedError

    async def summarize(self, system_instruction: str, prompt: str) -> str | None:
        raise NotImplementedError


class NullTextProvider(TextModelProvider):
    name = "none"
    configured = False

    async def interpret_request(self, messages: list[dict]) -> str | None:
        return None

    async def summarize(self, system_instruction: str, prompt: str) -> str | None:
        return None


class GeminiTextProvider(TextModelProvider):
    name = "gemini-text"
    configured = True

    async def interpret_request(self, messages: list[dict]) -> str | None:
        transcript = "\n".join(
            f"{item.get('role', 'user')}: {item.get('content', '')}" for item in messages
        )
        return await self.summarize(
            "Interpret the request and answer briefly. Do not invent production facts.",
            transcript,
        )

    async def summarize(self, system_instruction: str, prompt: str) -> str | None:
        if not GEMINI_API_KEY:
            return None
        payload = {
            "systemInstruction": {"parts": [{"text": system_instruction}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 700},
        }
        url = f"{GEMINI_API_BASE}/v1beta/models/{GEMINI_MODEL}:generateContent"
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(min(GEMINI_TIMEOUT_SECONDS, 40), connect=10.0),
                trust_env=False,
            ) as client:
                response = await client.post(
                    url,
                    headers={"x-goog-api-key": GEMINI_API_KEY},
                    json=payload,
                )
            if response.status_code != 200:
                return None
            body = response.json()
            candidates = body.get("candidates") or []
            if not candidates:
                return None
            parts = candidates[0].get("content", {}).get("parts", [])
            text = "".join(part.get("text", "") for part in parts).strip()
            return text or None
        except (httpx.HTTPError, json.JSONDecodeError):
            return None


def get_provider() -> TextModelProvider:
    if GEMINI_API_KEY:
        return GeminiTextProvider()
    return NullTextProvider()


def status() -> dict:
    provider = get_provider()
    return {
        "provider": provider.name,
        "configured": provider.configured,
        "required_for_structured_operations": False,
    }
