"""Live smoke test for the conversational production API.

Requires a running backend with a valid GEMINI_API_KEY and real sample
images. This makes real model calls; it verifies behaviour, not mocks.

Usage:
    python scripts/smoke_conversation.py --images C:/path/to/samples
Optional extra images per role default to the generated image.
"""

import argparse
import asyncio
import sys
from pathlib import Path

import httpx

ROLES = ("character", "environment", "mastershot", "generated")


def find_image(directory: Path, role: str) -> Path:
    for pattern in (f"{role}.*", f"{role}_*.*", f"*{role}*"):
        matches = sorted(directory.glob(pattern))
        for match in matches:
            if match.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
                return match
    raise SystemExit(f"Missing sample image for role '{role}' in {directory}")


class Runner:
    def __init__(self) -> None:
        self.failures = 0

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        status = "PASS" if ok else "FAIL"
        suffix = f" — {detail}" if detail else ""
        print(f"{status}  {name}{suffix}")
        if not ok:
            self.failures += 1


async def post_message(client: httpx.AsyncClient, session_id: str, text: str) -> httpx.Response:
    return await client.post(f"/api/sessions/{session_id}/messages", json={"message": text})


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--images", required=True, type=Path)
    parser.add_argument("--legacy", action="store_true", help="also test /api/qa/analyze")
    args = parser.parse_args()

    runner = Runner()
    images = {role: find_image(args.images, role) for role in ROLES}
    alt = None
    for name in ("generated_alt", "alt", "version2"):
        try:
            alt = find_image(args.images, name)
            break
        except SystemExit:
            continue
    alt = alt or images["generated"]

    async with httpx.AsyncClient(
        base_url=args.base_url, timeout=300.0, trust_env=False
    ) as client:
        health = await client.get("/api/health")
        runner.check(
            "health endpoint",
            health.status_code == 200 and health.json().get("ai_configured") is True,
            health.text[:120],
        )

        created = await client.post("/api/sessions")
        session_id = created.json().get("session_id", "")
        runner.check("create session", created.status_code == 201 and bool(session_id))

        blank = await post_message(client, session_id, "Is the character correct?")
        runner.check("message without prompt is rejected", blank.status_code == 400, blank.text[:120])

        patched = await client.patch(
            f"/api/sessions/{session_id}",
            json={"original_prompt": (
                "Wide two-shot of Arun and Sania in a cluttered nighttime "
                "newsroom, Arun slightly behind Sania."
            )},
        )
        runner.check("save original prompt", patched.status_code == 200)

        uploaded = {}
        for role, path in images.items():
            response = await client.post(
                f"/api/sessions/{session_id}/images",
                data={"role": role},
                files={"file": (path.name, path.read_bytes(), "image/jpeg")},
            )
            uploaded[role] = response.json().get("id") if response.status_code == 201 else None
            runner.check(f"upload {role}", response.status_code == 201, response.text[:120])

        image = await client.get(f"/api/sessions/{session_id}/images/{uploaded['character']}")
        runner.check(
            "serve stored image",
            image.status_code == 200 and len(image.content) > 0,
            str(image.status_code),
        )

        unknown = await client.post(
            f"/api/sessions/{session_id}/messages",
            json={"message": "hi", "asset_ids": ["does-not-exist"]},
        )
        runner.check("unknown asset id is rejected", unknown.status_code == 400)

        first = await post_message(client, session_id, "Is the character correct? Answer briefly.")
        first_body = first.json() if first.status_code == 200 else {}
        assistant = first_body.get("assistant_message", {})
        runner.check("single-aspect reply", first.status_code == 200 and bool(assistant.get("text")))
        runner.check("single-aspect reply has no report", assistant.get("report") is None)

        follow_up = await post_message(
            client, session_id, "And what about the environment? Is it consistent?"
        )
        runner.check(
            "follow-up without re-upload",
            follow_up.status_code == 200
            and bool(follow_up.json()["assistant_message"]["text"]),
        )

        report = await post_message(client, session_id, "Give me the full QA report.")
        report_body = report.json()["assistant_message"] if report.status_code == 200 else {}
        qa = report_body.get("report") or {}
        runner.check(
            "full report is returned on request",
            report.status_code == 200
            and bool(qa.get("checks"))
            and bool(report_body.get("corrected_prompt")),
            report.text[:160],
        )

        second_version = await client.post(
            f"/api/sessions/{session_id}/images",
            data={"role": "generated"},
            files={"file": (alt.name, alt.read_bytes(), "image/jpeg")},
        )
        runner.check("upload second generated version", second_version.status_code == 201)
        comparison = await post_message(
            client, session_id, "What changed between the two generated versions? Answer briefly."
        )
        comparison_reply = (
            comparison.json()["assistant_message"]["text"] if comparison.status_code == 200 else ""
        )
        runner.check(
            "version comparison reply",
            comparison.status_code == 200 and "G1" in comparison_reply and "G2" in comparison_reply,
            comparison_reply[:160],
        )

        history = await client.get(f"/api/sessions/{session_id}/history")
        runner.check(
            "history retains messages",
            history.status_code == 200 and len(history.json()) >= 8,
        )

        other = await client.post("/api/sessions")
        other_id = other.json()["session_id"]
        other_history = await client.get(f"/api/sessions/{other_id}/history")
        runner.check(
            "sessions are isolated",
            other_history.status_code == 200 and other_history.json() == [],
        )
        await client.delete(f"/api/sessions/{other_id}")

        if args.legacy:
            form = {
                "original_prompt": "Wide two-shot of Arun and Sania in a newsroom.",
            }
            files = {
                f"{role}_reference" if role != "generated" else "generated_image": (
                    images[role].name,
                    images[role].read_bytes(),
                    "image/jpeg",
                )
                for role in ROLES
            }
            legacy = await client.post("/api/qa/analyze", data=form, files=files)
            legacy_body = legacy.json() if legacy.status_code == 200 else {}
            runner.check(
                "legacy one-shot QA endpoint",
                legacy.status_code == 200 and bool(legacy_body.get("checks")),
                legacy.text[:160],
            )

        deleted = await client.delete(f"/api/sessions/{session_id}")
        gone = await client.get(f"/api/sessions/{session_id}")
        runner.check("delete session removes it", deleted.status_code == 204 and gone.status_code == 404)

    print()
    if runner.failures:
        print(f"{runner.failures} check(s) failed.")
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
