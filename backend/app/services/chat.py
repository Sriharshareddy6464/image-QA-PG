from app.config import CHAT_HISTORY_MESSAGES, CHAT_MAX_IMAGES, CHAT_RECENT_GENERATED
from app.schemas.chat_schema import CHAT_RESPONSE_SCHEMA, ChatAnswer, ImageAsset, MessageExchange
from app.services import prompt_builder, vision
from app.services.sessions import SessionState, SessionStore
from app.services.vision import VisionNotConfiguredError, _generate_json, _inline_image, _parse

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


async def reply(
    store: SessionStore, state: SessionState, message: str, asset_ids: list[str]
) -> MessageExchange:
    if not vision.is_configured():
        raise VisionNotConfiguredError

    chosen, attached = _resolve(store, state, asset_ids)
    labels = labels_for(state)

    parts: list[dict] = [{"text": _context_block(state, chosen, labels)}]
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
