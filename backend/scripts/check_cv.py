"""Live check for local computer-vision evidence on query sessions.

Runs against a started backend. Uploads a synthetic frame so the CV path
is exercised without external services, then verifies the analysis API and
(optionally) the chat reply. With no API key the chat reply is produced
locally from measurements; pass --chat to also exercise the model path
when a key is configured.

Usage:
    python scripts/check_cv.py --base-url http://127.0.0.1:8000
"""

import argparse
import asyncio
import sys
import time

import httpx
import numpy as np

try:
    import cv2
except Exception:  # pragma: no cover - optional dependency
    cv2 = None

TERMINAL = {"ready", "failed"}


class Runner:
    def __init__(self) -> None:
        self.failures = 0

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        print(f"{'PASS' if ok else 'FAIL'}  {name}{f' — {detail}' if detail else ''}")
        if not ok:
            self.failures += 1


def frame_png() -> bytes:
    if cv2 is None:
        raise SystemExit("OpenCV is required to build the synthetic frame.")
    image = np.zeros((640, 480, 3), np.uint8)
    image[:] = (36, 24, 48)
    cv2.rectangle(image, (120, 90), (360, 520), (70, 120, 190), -1)
    cv2.circle(image, (240, 210), 58, (205, 185, 165), -1)
    cv2.putText(image, "FRAME", (150, 470), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (245, 245, 245), 3)
    ok, buffer = cv2.imencode(".png", image)
    if not ok:
        raise SystemExit("Could not encode the synthetic frame.")
    return buffer.tobytes()


async def wait_for_analysis(client: httpx.AsyncClient, session_id: str, timeout: float = 45.0):
    deadline = time.monotonic() + timeout
    latest: dict = {}
    while time.monotonic() < deadline:
        response = await client.get(f"/api/sessions/{session_id}/analyses")
        if response.status_code == 200:
            items = response.json().get("items", [])
            latest = items[0] if items else {}
            if latest.get("status") in TERMINAL:
                return latest
        await asyncio.sleep(1.0)
    return latest


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--chat", action="store_true", help="also exercise the model reply")
    args = parser.parse_args()

    runner = Runner()
    async with httpx.AsyncClient(base_url=args.base_url, timeout=120.0, trust_env=False) as client:
        health = await client.get("/api/health")
        body = health.json() if health.status_code == 200 else {}
        modules = (body.get("computer_vision") or {}).get("modules", {})
        runner.check(
            "health reports the CV engine",
            health.status_code == 200 and modules.get("opencv") == "ready",
            str(modules),
        )

        created = await client.post("/api/sessions")
        session_id = created.json().get("session_id", "") if created.status_code == 201 else ""
        runner.check("create query session", bool(session_id))
        if not session_id:
            return 1

        uploaded = await client.post(
            f"/api/sessions/{session_id}/images",
            data={"role": "generated"},
            files={"file": ("frame.png", frame_png(), "image/png")},
        )
        asset_id = uploaded.json().get("id") if uploaded.status_code == 201 else None
        runner.check("upload frame", uploaded.status_code == 201, uploaded.text[:120])

        if asset_id:
            analysis = await wait_for_analysis(client, session_id)
            evidence = analysis.get("evidence") or {}
            runner.check("auto analysis reaches ready", analysis.get("status") == "ready")
            runner.check("OpenCV evidence is present", evidence.get("status") == "ok")
            runner.check(
                "quality and palette measured",
                bool(evidence.get("quality")) and bool((evidence.get("colors") or {}).get("dominant")),
            )
            runner.check(
                "unavailable modules stay explicit",
                (evidence.get("detections") or {}).get("status")
                in {"ok", "unavailable", "disabled"}
                and "modules" in (evidence.get("engine") or {}),
            )

            rerun = await client.post(f"/api/sessions/{session_id}/images/{asset_id}/analyze")
            runner.check("manual re-run accepted", rerun.status_code == 202, rerun.text[:120])
            again = await wait_for_analysis(client, session_id)
            runner.check("re-run reaches ready", again.get("status") in TERMINAL)

            direct = await client.get(f"/api/sessions/{session_id}/images/{asset_id}/analysis")
            runner.check(
                "single-asset analysis endpoint",
                direct.status_code == 200
                and direct.json().get("asset_id") == asset_id,
            )

            if not body.get("ai_configured"):
                reply = await client.post(
                    f"/api/sessions/{session_id}/messages",
                    json={"message": "Describe the measured quality and palette."},
                )
                text = ""
                if reply.status_code == 200:
                    text = reply.json()["assistant_message"]["text"]
                runner.check(
                    "keyless reply uses local measurements",
                    reply.status_code == 200
                    and ("palette" in text.lower() or "sharpness" in text.lower())
                    and "Limits:" in text,
                    text[:160],
                )
                runner.check(
                    "keyless reply exposes analysis in history",
                    len((await client.get(f"/api/sessions/{session_id}/history")).json()) == 2,
                )
            elif args.chat:
                await client.patch(
                    f"/api/sessions/{session_id}",
                    json={"original_prompt": "A figure stands in a dark doorway."},
                )
                reply = await client.post(
                    f"/api/sessions/{session_id}/messages",
                    json={"message": "Is the frame usable? Answer briefly."},
                )
                runner.check(
                    "model reply",
                    reply.status_code == 200
                    and bool(reply.json()["assistant_message"]["text"]),
                    reply.text[:160],
                )
            else:
                print("SKIP  model reply — API key configured, pass --chat to call it")

        deleted = await client.delete(f"/api/sessions/{session_id}")
        gone = await client.get(f"/api/sessions/{session_id}")
        runner.check("delete session", deleted.status_code == 204 and gone.status_code == 404)

    print()
    if runner.failures:
        print(f"{runner.failures} check(s) failed.")
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
