import json

from app.config import CHAT_HISTORY_MESSAGES, CHAT_MAX_IMAGES, CHAT_RECENT_GENERATED
from app.schemas.chat_schema import CHAT_RESPONSE_SCHEMA, ChatAnswer, ImageAsset, MessageExchange
from app.services import prompt_builder, vision
from app.services.sessions import SessionState, SessionStore
from app.services.stores import batch_store
from app.services.vision import _generate_json, _inline_image, _parse

LABEL_PREFIX = {"character": "C", "environment": "E", "mastershot": "M", "generated": "G"}
ROLE_CAPTION = {
    "character": "character reference",
    "environment": "environment reference",
    "mastershot": "mastershot reference",
    "generated": "generated image version",
}


class ChatContextError(Exception):
    """Raised when the session lacks the context needed to answer."""


def labels_for(state: SessionState) -> dict[str, str]:
    counters: dict[str, int] = {}
    labels: dict[str, str] = {}
    for asset in state.assets:
        prefix = LABEL_PREFIX[asset.role]
        counters[prefix] = counters.get(prefix, 0) + 1
        labels[asset.id] = f"{prefix}{counters[prefix]}"
    return labels


def _resolve(
    store: SessionStore, state: SessionState, asset_ids: list[str]
) -> tuple[list[ImageAsset], list[ImageAsset]]:
    if not state.original_prompt.strip():
        raise ChatContextError(
            "Add the original generation prompt before asking questions."
        )

    attached: list[ImageAsset] = []
    seen_requested: set[str] = set()
    for asset_id in asset_ids:
        if asset_id in seen_requested:
            continue
        seen_requested.add(asset_id)
        asset = store.asset(state, asset_id)
        if asset is None:
            raise ChatContextError("asset_ids: unknown asset for this session.")
        attached.append(asset)

    by_role: dict[str, list[ImageAsset]] = {"character": [], "environment": [], "mastershot": [], "generated": []}
    for asset in state.assets:
        by_role[asset.role].append(asset)

    chosen: list[ImageAsset] = [
        *by_role["character"],
        *by_role["environment"],
        *by_role["mastershot"],
        *by_role["generated"][-CHAT_RECENT_GENERATED:],
    ]
    chosen_ids = {a.id for a in chosen}
    for asset in attached:
        if asset.id not in chosen_ids:
            chosen.append(asset)
            chosen_ids.add(asset.id)

    if len(chosen) > CHAT_MAX_IMAGES:
        raise ChatContextError(
            f"Too many images in context ({len(chosen)} > {CHAT_MAX_IMAGES}). "
            "Remove some references or generated versions."
        )
    return chosen, attached


def _history(state: SessionState) -> list[dict]:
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


def _context_block(state: SessionState, chosen: list[ImageAsset], labels: dict[str, str]) -> str:
    inventory = "\n".join(
        f"[{labels[a.id]}] {ROLE_CAPTION[a.role]} — {a.filename}" for a in chosen
    ) or "(no images uploaded yet)"
    return f"""PRODUCTION SESSION CONTEXT
Original generation prompt:
\"\"\"{state.original_prompt.strip()}\"\"\"

Images attached to this message, in order:
{inventory}

The images follow this text, each preceded by its label. Answer the
user's message using only this session's context."""


def _analyses(state: SessionState) -> dict:
    return {item.asset_id: item for item in batch_store.list_asset_analyses(state.id)}


def _evidence_block(state: SessionState) -> str | None:
    entries: list[dict] = []
    for analysis in batch_store.list_asset_analyses(state.id):
        if analysis.status != "ready" or not analysis.evidence:
            continue
        evidence = analysis.evidence
        entry: dict = {"asset_id": analysis.asset_id}
        quality = evidence.get("quality") or {}
        if quality:
            entry["quality"] = {
                "usable": quality.get("usable"),
                "flags": quality.get("flags"),
                "sharpness": quality.get("sharpness"),
                "brightness": quality.get("brightness"),
            }
        colors = (evidence.get("colors") or {}).get("dominant") or []
        if colors:
            entry["dominant_colors"] = [item.get("hex") for item in colors[:4]]
        detection_data = evidence.get("detections") or {}
        if detection_data.get("status") == "ok" and detection_data.get("counts"):
            entry["object_counts"] = detection_data["counts"]
        ocr_text = (evidence.get("ocr") or {}).get("text")
        if ocr_text:
            entry["ocr_text"] = ocr_text[:400]
        landmarks = evidence.get("landmarks") or {}
        if landmarks.get("faces") is not None:
            entry["faces"] = landmarks.get("faces")
        spatial = evidence.get("spatial") or {}
        if spatial.get("overlaps"):
            entry["spatial_overlaps"] = spatial["overlaps"][:6]
        role = evidence.get("asset_role") or {}
        if role.get("role"):
            entry["asset_role"] = {
                "role": role.get("role"),
                "source": role.get("source"),
                "confidence": role.get("confidence"),
            }
        classification = evidence.get("classification") or {}
        confident = classification.get("confident_labels") or []
        uncertain = classification.get("uncertain_labels") or []
        if confident or uncertain or classification.get("status") not in {None, "ok"}:
            entry["visual_content"] = {
                "status": classification.get("status"),
                "method": classification.get("method"),
                "confident": confident,
                "uncertain": uncertain,
                "people_presence": (classification.get("person") or {}).get("presence"),
            }
        entries.append(entry)
    if not entries:
        return None
    return (
        "LOCAL COMPUTER-VISION EVIDENCE (measured on-device; observations only, "
        "not semantic identity or prompt-compliance verdicts):\n"
        + json.dumps(entries, ensure_ascii=False)
    )


def _local_reply(state: SessionState, chosen: list[ImageAsset], labels: dict[str, str]) -> str:
    analyses = _analyses(state)
    if not chosen:
        chosen = list(state.assets)
    lines = [
        "Local visual analysis (computed on this server; no AI key used).",
    ]
    analysed = 0
    for asset in chosen:
        label = labels.get(asset.id, asset.filename)
        analysis = analyses.get(asset.id)
        if analysis is None:
            lines.append(f"- [{label}] {asset.filename}: not analysed yet.")
            continue
        if analysis.status != "ready" or not analysis.evidence:
            detail = analysis.error or analysis.status
            lines.append(f"- [{label}] {asset.filename}: analysis {detail}.")
            continue
        analysed += 1
        evidence = analysis.evidence
        quality = evidence.get("quality") or {}
        colors = (evidence.get("colors") or {}).get("dominant") or []
        counts = (evidence.get("detections") or {}).get("counts") or {}
        detection_ok = (evidence.get("detections") or {}).get("status") == "ok"
        ocr_text = (evidence.get("ocr") or {}).get("text") or ""
        landmarks = evidence.get("landmarks") or {}
        facts = []
        if quality:
            facts.append(
                f"usable={quality.get('usable')} flags={', '.join(quality.get('flags') or []) or 'none'}"
            )
        if colors:
            facts.append("palette " + ", ".join(str(item.get("hex")) for item in colors[:4]))
        if counts and detection_ok:
            facts.append(
                "objects "
                + ", ".join(
                    f"{key} {counts[key]}"
                    for key in ("total", "person")
                    if isinstance(counts.get(key), int)
                )
            )
        if ocr_text:
            facts.append(f"text “{ocr_text[:160]}”")
        if landmarks.get("status") == "ok":
            facts.append(f"faces {landmarks.get('faces', 0)}")
        role = evidence.get("asset_role") or {}
        if role.get("role"):
            facts.append(f"role {role.get('role')} ({role.get('source')})")
        classification = evidence.get("classification") or {}
        confident = classification.get("confident_labels") or []
        if confident:
            facts.append("content " + ", ".join(confident))
        elif classification.get("status") in {"partial", "unavailable", "failed", "disabled", "skipped"}:
            facts.append(f"content {classification.get('status')}")
        lines.append(f"- [{label}] {asset.filename}: " + "; ".join(facts))
    if analysed == 0:
        lines.append(
            "Run Analyze on an image to compute quality, colours, detected object classes, "
            "OCR text and landmark geometry."
        )
    lines.append(
        "Limits: these measurements cannot establish character identity, environment "
        "matching or semantic prompt compliance. Configure GEMINI_API_KEY for that "
        "comparison; structured batch prompts still work without any key."
    )
    return "\n".join(lines)


async def reply(
    store: SessionStore, state: SessionState, message: str, asset_ids: list[str]
) -> MessageExchange:
    labels = labels_for(state)
    if not vision.is_configured():
        chosen = [asset for asset in state.assets if asset.id in set(asset_ids)] or list(
            state.assets
        )
        text = _local_reply(state, chosen, labels)
        user_message = store.append_message(
            state, role="user", text=message, asset_ids=[a.id for a in chosen]
        )
        assistant_message = store.append_message(state, role="assistant", text=text)
        return MessageExchange(user_message=user_message, assistant_message=assistant_message)

    chosen, attached = _resolve(store, state, asset_ids)

    parts: list[dict] = [{"text": _context_block(state, chosen, labels)}]
    evidence = _evidence_block(state)
    if evidence:
        parts.append({"text": evidence})
    for asset in chosen:
        parts.append(
            {"text": f"IMAGE [{labels[asset.id]}] — {ROLE_CAPTION[asset.role]}: {asset.filename}"}
        )
        parts.append(_inline_image(store.read_asset(state, asset), asset.mime_type))
    parts.append({"text": f"USER MESSAGE:\n{message}"})

    text = await _generate_json(
        parts,
        CHAT_RESPONSE_SCHEMA,
        "conversation reply",
        system_instruction=prompt_builder.chat_instructions(),
        history=_history(state),
    )
    answer = _parse(text, ChatAnswer, "conversation reply")

    user_message = store.append_message(
        state, role="user", text=message, asset_ids=[a.id for a in attached]
    )
    assistant_message = store.append_message(
        state,
        role="assistant",
        text=answer.reply,
        report=answer.report,
        corrected_prompt=answer.corrected_prompt,
    )
    return MessageExchange(user_message=user_message, assistant_message=assistant_message)
