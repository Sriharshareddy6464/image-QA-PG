"""Checks for the two-layer M2 classification (asset role vs visual content).

Direct mode (inside the backend environment):

    python scripts/check_classification.py

HTTP mode (exercises upload -> analysis -> persisted evidence and chat):

    python scripts/check_classification.py --base-url http://127.0.0.1:8000

Direct checks run the real local CLIP model on repository fixtures when its
artifacts are present. They verify predictions, uncertainty gating, metadata
only asset roles, same-image role separation and failure isolation.
"""

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

import numpy as np

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None

from app.services.cv import asset_role, classifier
from app.services.cv import engine as cv_engine

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "classification"
ALLOWED_ROLES = {
    "character_reference",
    "environment_reference",
    "mastershot",
    "production_shot",
    "document",
    "other",
    "unknown",
}
TERMINAL = {"ready", "failed"}


class Runner:
    def __init__(self) -> None:
        self.failures = 0
        self.skips = 0

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        print(f"{'PASS' if ok else 'FAIL'}  {name}{f' — {detail}' if detail else ''}")
        if not ok:
            self.failures += 1

    def skip(self, name: str, reason: str) -> None:
        print(f"SKIP  {name} — {reason}")
        self.skips += 1


def role_checks(runner: Runner) -> None:
    cases = [
        ("query character", {"source": "query", "category": "character"}, "character_reference", "upload_metadata"),
        ("query environment", {"source": "query", "category": "environment"}, "environment_reference", "upload_metadata"),
        ("query mastershot", {"source": "query", "category": "mastershot"}, "mastershot", "upload_metadata"),
        ("query generated", {"source": "query", "category": "generated"}, "production_shot", "upload_metadata"),
        ("batch character_reference", {"source": "batch", "category": "character_reference"}, "character_reference", "upload_metadata"),
        ("batch environment_reference", {"source": "batch", "category": "environment_reference"}, "environment_reference", "upload_metadata"),
        ("batch mastershot_image", {"source": "batch", "category": "mastershot_image"}, "mastershot", "upload_metadata"),
        ("batch screenplay_script", {"source": "batch", "category": "screenplay_script"}, "document", "upload_metadata"),
        ("batch production_shots_excel", {"source": "batch", "category": "production_shots_excel"}, "document", "upload_metadata"),
        ("project file", {"source": "project", "category": "screenplay"}, "document", "project_metadata"),
    ]
    for name, context, expected_role, expected_source in cases:
        result = asset_role.classify(context)
        runner.check(
            f"role: {name}",
            result["role"] == expected_role
            and result["status"] == "ok"
            and result["confidence"] == 1.0
            and result["source"] == expected_source
            and result["visual_inference"] is False
            and result["provenance"]["uses_image_pixels"] is False,
            f"{result['role']} ({result['source']})",
        )

    unknown = asset_role.classify(None)
    runner.check(
        "role: missing context returns unknown with zero confidence",
        unknown["role"] == "unknown"
        and unknown["status"] == "unknown"
        and unknown["confidence"] == 0.0
        and unknown["visual_inference"] is False,
    )
    empty = asset_role.classify({"source": "query", "category": ""})
    runner.check("role: empty category returns unknown", empty["role"] == "unknown")
    other = asset_role.classify({"source": "batch", "category": "mood_board"})
    runner.check(
        "role: unrecognised explicit category maps to other",
        other["role"] == "other" and other["confidence"] == 1.0,
    )
    no_source = asset_role.classify({"category": "character"})
    runner.check(
        "role: category without known source stays unknown",
        no_source["role"] == "unknown" and no_source["status"] == "unknown",
    )
    runner.check(
        "role: values stay inside the documented vocabulary",
        set(asset_role.ROLE_VALUES) == ALLOWED_ROLES,
    )


def load_manifest() -> list[dict]:
    return json.loads((FIXTURE_DIR / "manifest.json").read_text(encoding="utf-8"))["images"]


def fixture_checks(runner: Runner, model_ready: bool) -> None:
    manifest = load_manifest()
    missing = [item["file"] for item in manifest if not (FIXTURE_DIR / item["file"]).is_file()]
    runner.check("all fixture files exist", not missing, ", ".join(missing))

    if not model_ready:
        runner.skip("real CLIP predictions on fixtures", "classifier model or dependencies unavailable")
        return

    min_conf = classifier.CV_CLASSIFICATION_MIN_CONFIDENCE
    for item in manifest:
        path = FIXTURE_DIR / item["file"]
        image = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if image is None:
            runner.check(f"{item['file']} decodes", False)
            continue
        result = classifier.classify(image, detection={"status": "unavailable"})
        groups = result.get("groups") or {}
        runner.check(
            f"{item['file']} uses the local CLIP model",
            result.get("status") == "ok"
            and result.get("method") == "zero_shot_clip"
            and (result.get("model") or {}).get("id") == classifier.MODEL_ID
            and bool((result.get("model") or {}).get("framework_version"))
            and "prompt_version" in (result.get("model") or {})
            and bool((result.get("thresholds") or {})),
            f"{(result.get('model') or {}).get('id')} · {(result.get('model') or {}).get('framework_version')}",
        )

        for group, expected_label in item["expected_confident"].items():
            entry = groups.get(group) or {}
            scores = {row["label"]: row["confidence"] for row in entry.get("scores") or []}
            ok = (
                entry.get("label") == expected_label
                and entry.get("uncertain") is False
                and entry.get("confidence", 0) >= min_conf
            )
            runner.check(
                f"{item['file']}: {group} -> {expected_label}",
                ok,
                f"got {entry.get('label')} @ {entry.get('confidence')} (min {min_conf})",
            )
            label_in_list = expected_label in result.get("confident_labels", [])
            runner.check(f"{item['file']}: {expected_label} marked confident", label_in_list, str(scores))

        confident = set(result.get("confident_labels") or [])
        forbidden_hit = sorted(confident & set(item.get("forbidden_labels") or []))
        runner.check(
            f"{item['file']}: forbidden labels stay unconfident",
            not forbidden_hit,
            ", ".join(forbidden_hit) or "none",
        )

        person = result.get("person") or {}
        expected_person = item.get("expected_person")
        if expected_person == "absent_or_uncertain":
            ok = person.get("presence") in {"absent", "uncertain"}
        else:
            ok = person.get("presence") == expected_person
        runner.check(
            f"{item['file']}: people presence {expected_person}",
            ok,
            str(person),
        )
        runner.check(
            f"{item['file']}: person count not invented without detector",
            person.get("count") is None and person.get("count_source") is None,
        )
        runner.check(
            f"{item['file']}: uncertainty flags match threshold",
            all(
                entry.get("uncertain") == (entry.get("confidence", 1.0) < min_conf)
                for entry in groups.values()
                if entry.get("status") == "ok"
            )
            and confident == {row["label"] for row in result.get("labels", []) if not row["uncertain"]},
        )


def content_mechanics_checks(runner: Runner, model_ready: bool) -> None:
    manifest = load_manifest()
    portrait = FIXTURE_DIR / "photo_person_portrait.jpg"
    image = cv2.imread(str(portrait), cv2.IMREAD_COLOR)
    document_image = cv2.imread(str(FIXTURE_DIR / "document_text_page.png"), cv2.IMREAD_COLOR)

    with_count = classifier.classify(
        document_image, detection={"status": "ok", "counts": {"person": 1, "total": 3}}
    )
    person = with_count.get("person") or {}
    runner.check(
        "person count comes from detector when available",
        person.get("count") == 1
        and person.get("count_source") == "yolo"
        and person.get("presence") == "present"
        and person.get("presence_source") == "yolo_count",
        str(person),
    )
    runner.check(
        "classification never claims character identity",
        "character" not in " ".join(row["label"] for row in with_count.get("labels", []))
        and "never identify characters" in (with_count.get("note") or "").lower(),
    )
    runner.check(
        "groups cover the required visual attributes",
        set(classifier.PROMPTS) >= {"setting", "architecture", "landscape", "style", "time_of_day", "people"},
        str(list(classifier.PROMPTS)),
    )

    if not model_ready:
        runner.skip("uncertainty gating checks", "classifier model unavailable")
    else:
        original_threshold = classifier.CV_CLASSIFICATION_MIN_CONFIDENCE
        try:
            classifier.CV_CLASSIFICATION_MIN_CONFIDENCE = 0.99
            strict = classifier.classify(image)
            runner.check(
                "high threshold turns every label uncertain",
                strict.get("confident_labels") == []
                and all(entry.get("uncertain") is True for entry in strict["groups"].values())
                and len(strict.get("uncertain_labels", [])) == len(classifier.GROUP_ORDER),
                f"confident={strict.get('confident_labels')}",
            )
        finally:
            classifier.CV_CLASSIFICATION_MIN_CONFIDENCE = original_threshold

        sample = classifier.classify(document_image)
        runner.check(
            "label confidences are bounded probabilities",
            all(
                0.0 < row["confidence"] <= 1.0
                for row in sample.get("labels", [])
            ),
        )


def separation_checks(runner: Runner, model_ready: bool) -> None:
    path = FIXTURE_DIR / "photo_landscape_matterhorn.jpg"
    payload = path.read_bytes()

    production = cv_engine.analyze_image(
        payload, context={"source": "query", "category": "generated", "mime_type": "image/jpeg"}
    )
    character = cv_engine.analyze_image(
        payload, context={"source": "query", "category": "character", "mime_type": "image/jpeg"}
    )
    batch_master = cv_engine.analyze_image(
        payload, context={"source": "batch", "category": "mastershot_image", "mime_type": "image/jpeg"}
    )
    no_context = cv_engine.analyze_image(payload)

    runner.check(
        "evidence carries separate asset_role and classification sections",
        isinstance(production.get("asset_role"), dict)
        and isinstance(production.get("classification"), dict)
        and production["asset_role"].get("role") == "production_shot"
        and production["classification"].get("status") in {"ok", "partial", "unavailable", "failed"},
        f"role={production['asset_role'].get('role')} · content={production['classification'].get('status')}",
    )
    runner.check(
        "same image under different upload roles changes only the role",
        character["asset_role"].get("role") == "character_reference"
        and batch_master["asset_role"].get("role") == "mastershot"
        and character["classification"] == production["classification"]
        and batch_master["classification"] == production["classification"],
        f"{production['asset_role']['role']} / {character['asset_role']['role']} / {batch_master['asset_role']['role']}",
    )
    runner.check(
        "missing context yields unknown role while content still classifies",
        no_context["asset_role"].get("role") == "unknown"
        and no_context["classification"].get("status") == production["classification"].get("status"),
        f"role={no_context['asset_role'].get('role')}",
    )
    runner.check(
        "asset role declares metadata-only provenance",
        production["asset_role"].get("visual_inference") is False
        and production["asset_role"].get("provenance", {}).get("uses_image_pixels") is False,
    )
    if model_ready:
        content = production["classification"]
        runner.check(
            "production shot content labels are visual characteristics",
            "landscape" in content.get("confident_labels", [])
            and "production_shot" not in content.get("confident_labels", [])
            and "character_reference" not in content.get("confident_labels", [])
            and content.get("model", {}).get("prompt_version") == classifier.CV_CLASSIFICATION_PROMPT_VERSION,
            f"{production['asset_role']['role']} vs {content.get('confident_labels')}",
        )


def isolation_checks(runner: Runner, model_ready: bool) -> None:
    path = FIXTURE_DIR / "photo_landscape_matterhorn.jpg"
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    payload = path.read_bytes()

    original_model = classifier._model_result
    original_classify = classifier.classify
    try:
        def broken(*_args, **_kwargs):
            raise RuntimeError("simulated model failure")

        classifier._model_result = broken
        fallback = classifier.classify(
            image, detection={"status": "ok", "counts": {"person": 0, "total": 4}}
        )
        runner.check(
            "model failure falls back to deterministic measurements",
            fallback.get("status") == "partial"
            and fallback.get("method") == "opencv_heuristics"
            and (fallback.get("model") or {}).get("id") == "opencv-heuristics"
            and fallback.get("confident_labels") == []
            and bool(fallback.get("model_error"))
            and (fallback.get("groups") or {}).get("landscape", {}).get("status") == "unknown"
            and bool(fallback.get("measurements")),
            f"{fallback.get('status')} · {fallback.get('model_error', '')[:60]}",
        )
        runner.check(
            "fallback keeps heuristic day/style labels marked uncertain",
            all(
                entry.get("uncertain") is True
                for entry in fallback.get("groups", {}).values()
                if entry.get("label") is not None
            )
            and fallback.get("person", {}).get("presence") == "absent",
            str({k: v.get("label") for k, v in fallback.get("groups", {}).items() if v.get("label")}),
        )

        classifier._model_result = original_model
        classifier.classify = broken
        engine_result = cv_engine.analyze_image(
            payload, context={"source": "batch", "category": "environment_reference"}
        )
        runner.check(
            "engine isolates a crashing classifier",
            engine_result.get("status") == "ok"
            and engine_result["classification"].get("status") == "failed"
            and engine_result["classification"].get("labels") == []
            and engine_result["asset_role"].get("role") == "environment_reference"
            and bool(engine_result.get("quality")),
            str(engine_result["classification"].get("error", ""))[:80],
        )
    finally:
        classifier._model_result = original_model
        classifier.classify = original_classify

    original_enabled = classifier.CV_CLASSIFICATION_ENABLED
    try:
        classifier.CV_CLASSIFICATION_ENABLED = False
        disabled = classifier.classify(image)
        runner.check(
            "classification can be switched off",
            disabled.get("status") == "disabled"
            and disabled.get("confident_labels") == []
            and disabled.get("labels") == [],
        )
    finally:
        classifier.CV_CLASSIFICATION_ENABLED = original_enabled


# ------------------------------------------------------------------- HTTP


async def wait_for_analysis(client, session_id: str, timeout: float = 60.0):
    deadline = time.monotonic() + timeout
    latest = {}
    while time.monotonic() < deadline:
        response = await client.get(f"/api/sessions/{session_id}/analyses")
        if response.status_code == 200:
            items = response.json().get("items", [])
            latest = items[0] if items else {}
            if latest.get("status") in TERMINAL:
                return latest
        await asyncio.sleep(1.0)
    return latest


async def http_checks(runner: Runner, base_url: str) -> None:
    import httpx

    fixture = FIXTURE_DIR / "photo_landscape_matterhorn.jpg"
    payload = fixture.read_bytes()

    async with httpx.AsyncClient(base_url=base_url, timeout=120.0, trust_env=False) as client:
        health = await client.get("/api/health")
        body = health.json() if health.status_code == 200 else {}
        cv = body.get("computer_vision") or {}
        details = cv.get("module_details") or {}
        entry = details.get("classification") or {}
        runner.check(
            "health exposes classification module details",
            health.status_code == 200
            and entry.get("id") == "classification"
            and bool(entry.get("status")),
            f"{entry.get('status')} · {entry.get('model')}",
        )
        runner.check(
            "classification capability is declared",
            (cv.get("capabilities") or {}).get("classification", {}).get("implemented") is True
            and (cv.get("capabilities") or {}).get("classification", {}).get("asset_role", {}).get("implemented") is True,
        )

        session_ids = []
        analyses = {}
        for role in ("generated", "character"):
            created = await client.post("/api/sessions")
            if created.status_code != 201:
                runner.check(f"create session for role {role}", False, created.text[:120])
                continue
            session_id = created.json()["session_id"]
            session_ids.append(session_id)
            uploaded = await client.post(
                f"/api/sessions/{session_id}/images",
                data={"role": role},
                files={"file": (fixture.name, payload, "image/jpeg")},
            )
            runner.check(
                f"upload fixture as role {role}",
                uploaded.status_code == 201,
                uploaded.text[:120],
            )
            if uploaded.status_code == 201:
                analyses[role] = await wait_for_analysis(client, session_id)

        if len(analyses) == 2:
            first = (analyses["generated"].get("evidence") or {})
            second = (analyses["character"].get("evidence") or {})
            runner.check(
                "analysis evidence stores role and content separately",
                first.get("asset_role", {}).get("role") == "production_shot"
                and second.get("asset_role", {}).get("role") == "character_reference"
                and first.get("asset_role", {}).get("source") == "upload_metadata"
                and "classification" in first,
                f"{first.get('asset_role', {}).get('role')} / {second.get('asset_role', {}).get('role')}",
            )
            runner.check(
                "upload role does not change visual content labels",
                (first.get("classification") or {}).get("labels") == (second.get("classification") or {}).get("labels")
                and (first.get("classification") or {}).get("confident_labels")
                == (second.get("classification") or {}).get("confident_labels"),
            )
            content = first.get("classification") or {}
            refreshed = await client.get("/api/health")
            refreshed_cv = (
                refreshed.json().get("computer_vision") or {}
                if refreshed.status_code == 200
                else {}
            )
            entry_after = (refreshed_cv.get("module_details") or {}).get("classification") or entry
            if entry_after.get("status") == "ready" or content.get("method") == "zero_shot_clip":
                runner.check(
                    "health reports the classifier ready after its first inference",
                    entry_after.get("status") == "ready" and entry_after.get("verified") is True,
                    f"{entry_after.get('status')} · verified={entry_after.get('verified')}",
                )
                runner.check(
                    "HTTP analysis uses the real CLIP model",
                    content.get("status") == "ok"
                    and content.get("method") == "zero_shot_clip"
                    and "landscape" in content.get("confident_labels", [])
                    and "outdoor_scene" in content.get("confident_labels", []),
                    f"{content.get('status')} · {content.get('confident_labels')}",
                )
            else:
                runner.skip("HTTP CLIP prediction", f"classification module status={entry_after.get('status')}")

            if not body.get("ai_configured"):
                reply = await client.post(
                    f"/api/sessions/{session_ids[0]}/messages",
                    json={"message": "What is the role and visible content?"},
                )
                text = ""
                if reply.status_code == 200:
                    text = reply.json()["assistant_message"]["text"]
                runner.check(
                    "keyless reply separates role from content",
                    reply.status_code == 200
                    and "role production_shot (upload_metadata)" in text
                    and "content " in text
                    and "Limits:" in text,
                    text[:180],
                )

        for session_id in session_ids:
            await client.delete(f"/api/sessions/{session_id}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="", help="also verify HTTP flow")
    args = parser.parse_args()

    if cv2 is None:
        raise SystemExit("OpenCV is required for classification checks.")

    runner = Runner()
    model_ready = classifier.dependencies_available() and classifier.model_files_present()
    print(
        f"Classifier environment: model={'ready' if model_ready else 'unavailable'} "
        f"(deps={classifier.dependencies_available()}, files={classifier.model_files_present()})"
    )
    role_checks(runner)
    fixture_checks(runner, model_ready)
    content_mechanics_checks(runner, model_ready)
    separation_checks(runner, model_ready)
    isolation_checks(runner, model_ready)
    if args.base_url:
        asyncio.run(http_checks(runner, args.base_url))

    print()
    print(f"{runner.skips} skip(s), {runner.failures} failure(s).")
    if runner.failures:
        return 1
    print("All classification checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
