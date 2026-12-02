"""Live check for batch sessions: six categories, processing and prompts.

Uploads one file per production category (including a generated frame),
runs the local processing queue, verifies scene resolution and builds a
deterministic six-section prompt. No model call is involved.

Usage:
    python scripts/check_batch.py --base-url http://127.0.0.1:8000
"""

import argparse
import asyncio
import json
import sys
import time

import httpx
import numpy as np

try:
    import cv2
except Exception:  # pragma: no cover - optional dependency
    cv2 = None

SECTIONS = (
    "01. INSTRUCTION",
    "02. RULES & REGULATIONS",
    "03. REFERENCE LIST",
    "04. PROMPT 1",
    "06. NEGATIVE PROMPT",
)


class Runner:
    def __init__(self) -> None:
        self.failures = 0

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        print(f"{'PASS' if ok else 'FAIL'}  {name}{f' — {detail}' if detail else ''}")
        if not ok:
            self.failures += 1


def png_bytes() -> bytes:
    if cv2 is None:
        raise SystemExit("OpenCV is required to build the synthetic frame.")
    image = np.zeros((640, 480, 3), np.uint8)
    image[:] = (28, 22, 42)
    cv2.rectangle(image, (110, 80), (370, 530), (74, 116, 188), -1)
    cv2.circle(image, (240, 205), 56, (208, 188, 168), -1)
    cv2.putText(image, "MIRA", (165, 470), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (245, 245, 245), 3)
    ok, buffer = cv2.imencode(".png", image)
    if not ok:
        raise SystemExit("Could not encode the synthetic frame.")
    return buffer.tobytes()


FILES = [
    (
        "scripts",
        "structured_script",
        "scenes.json",
        "application/json",
        json.dumps(
            {
                "scenes": [
                    {
                        "scene id": "S01",
                        "scene index": "1",
                        "location": "Neon alley",
                        "time of day": "Night",
                        "characters": ["Mira", "Jon"],
                        "description": "Mira steps into the neon alley while Jon waits.",
                        "environment": "Rain-soaked alley with red signage",
                    },
                    {
                        "scene id": "S02",
                        "scene index": "2",
                        "location": "Tape room",
                        "time of day": "Night",
                        "characters": ["Mira"],
                        "description": "Mira studies photographs under a single bulb.",
                        "environment": "Cramped room lined with evidence photographs",
                    },
                ]
            }
        ).encode(),
    ),
    (
        "descriptions",
        "character_description",
        "characters.txt",
        "text/plain",
        b"Mira:\nappearance: lead detective, late 30s, short black hair\ncostume: charcoal trench coat, silver badge\n\nJon:\nappearance: informant, early 40s, weathered face\ncostume: grey hoodie\n",
    ),
    (
        "descriptions",
        "environment_description",
        "environment.txt",
        "text/plain",
        b"Neon alley:\nlighting: red and cyan signage on wet asphalt\nlayout: narrow corridor between brick buildings\n\nTape room:\nlighting: single hanging bulb, warm pool of light\nlayout: corkboard of photographs, steel table\n",
    ),
    (
        "mastershot_excel",
        "mastershot_excel",
        "mastershot.csv",
        "text/csv",
        b"shot id,scene id,shot type,framing,action,characters,environment,production prompt\nM1,S01,medium wide,centered two-shot,Mira enters the alley,\"Mira, Jon\",Neon alley,wide shot of the alley\n",
    ),
    (
        "production_shots_excel",
        "production_shots_excel",
        "shots.csv",
        "text/csv",
        b"shot id,scene id,shot type,framing,camera angle,camera movement,action,characters,environment,production prompt\nP1,S01,medium,slightly low,eye level,slow push in,Mira looks back at Jon,Mira,Neon alley,prompt one\n",
    ),
]

IMAGE_FILES = [
    ("references", "character_reference", "mira.png"),
    ("mastershot_images", "mastershot_image", "mastershot.png"),
]

TERMINAL = {"ready", "failed"}


async def wait_for_jobs(client: httpx.AsyncClient, batch_id: str, timeout: float = 90.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = await client.get(f"/api/batches/{batch_id}/processing")
        if response.status_code == 200:
            jobs = response.json()
            if jobs and all(job.get("status") in TERMINAL for job in jobs):
                return jobs
        await asyncio.sleep(1.0)
    return []


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()

    runner = Runner()
    batch_id = ""
    async with httpx.AsyncClient(base_url=args.base_url, timeout=180.0, trust_env=False) as client:
        created = await client.post("/api/batches")
        batch_id = created.json().get("batch_id", "") if created.status_code == 201 else ""
        runner.check("create batch session", bool(batch_id), created.text[:120])
        if not batch_id:
            return 1

        try:
            for category, kind, filename, mime, payload in FILES:
                response = await client.post(
                    f"/api/batches/{batch_id}/assets",
                    data={"category": category, "kind": kind},
                    files={"file": (filename, payload, mime)},
                )
                runner.check(f"upload {kind}", response.status_code == 201, response.text[:120])

            for category, kind, filename in IMAGE_FILES:
                response = await client.post(
                    f"/api/batches/{batch_id}/assets",
                    data={"category": category, "kind": kind},
                    files={"file": (filename, png_bytes(), "image/png")},
                )
                runner.check(f"upload {kind}", response.status_code == 201, response.text[:120])

            processed = await client.post(f"/api/batches/{batch_id}/process")
            runner.check("queue processing", processed.status_code in {200, 202})

            jobs = await wait_for_jobs(client, batch_id)
            runner.check("all jobs reach a terminal state", bool(jobs), f"{len(jobs)} jobs")
            runner.check(
                "no job failed",
                all(job.get("status") == "ready" for job in jobs),
                str([job.get("status") for job in jobs]),
            )

            scenes = await client.get(f"/api/batches/{batch_id}/scenes")
            scene_items = scenes.json() if scenes.status_code == 200 else []
            runner.check("scenes resolved", len(scene_items) >= 2, f"{len(scene_items)} scenes")

            detail = await client.get(f"/api/batches/{batch_id}/scenes/1")
            context = detail.json() if detail.status_code == 200 else {}
            runner.check(
                "scene 1 links characters",
                {item["name"] for item in context.get("characters", [])} >= {"Mira", "Jon"},
            )
            runner.check(
                "scene 1 resolves an environment",
                (context.get("environment") or {}).get("name") == "Neon alley",
            )
            runner.check("scene 1 links a shot", bool(context.get("shots")))

            prompt = await client.post(
                f"/api/batches/{batch_id}/scenes/1/prompts",
                json={"request": "keep the rain and neon"},
            )
            prompt_body = prompt.json() if prompt.status_code == 201 else {}
            output = prompt_body.get("output_text", "")
            runner.check("prompt generated", prompt.status_code == 201, prompt.text[:120])
            missing = [section for section in SECTIONS if section not in output]
            runner.check("six-section prompt", not missing, f"missing {missing}")

            chat = await client.post(
                f"/api/batches/{batch_id}/messages",
                json={"message": "Generate a batch prompt for scene 2"},
            )
            chat_body = chat.json() if chat.status_code == 200 else {}
            runner.check(
                "batch chat returns a prompt",
                bool(chat_body.get("prompt"))
                and "01. INSTRUCTION" in chat_body["prompt"].get("output_text", ""),
                chat.text[:160],
            )
        finally:
            await client.delete(f"/api/batches/{batch_id}")

    print()
    if runner.failures:
        print(f"{runner.failures} check(s) failed.")
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
