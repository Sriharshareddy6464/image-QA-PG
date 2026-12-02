from app.services import ai
from app.services.batches import BatchMessage, BatchPrompt, BatchState, BatchStore
from app.services.prompt_engine import generate_prompt, interpret
from app.services.prompt_engine.scene_context import build_context


async def reply(
    store: BatchStore, state: BatchState, message: str
) -> tuple[BatchMessage, BatchMessage, BatchPrompt | None]:
    user_message = store.append_message(state, role="user", text=message)
    intent = interpret(message)
    prompt: BatchPrompt | None = None
    text: str

    if intent.intent == "generate_batch_prompt":
        if not intent.scene_ref:
            text = _scene_prompt(state, store, "Select the scene you want prompts for.")
        else:
            result = generate_prompt(store, state.id, intent.scene_ref)
            if result is None:
                text = _scene_prompt(
                    state,
                    store,
                    f"Scene '{intent.scene_ref}' was not found in this batch.",
                )
            else:
                prompt = store.add_prompt(
                    state.id,
                    scene_id=result["meta"].get("scene_id"),
                    scene_index=result["meta"].get("scene_index"),
                    request_text=message,
                    status=result["status"],
                    output_text=result["output"],
                    meta=result["meta"],
                )
                text = result["output"]
    elif intent.intent == "list_scenes":
        text = _scene_list(store, state)
    elif intent.intent == "scene_summary":
        context = build_context(store, state.id, intent.scene_ref or "1")
        text = (
            _scene_summary(context)
            if context is not None
            else _scene_prompt(
                state, store, f"Scene '{intent.scene_ref}' was not found in this batch."
            )
        )
    else:
        text = await _batch_summary(store, state, message)

    assistant_message = store.append_message(
        state,
        role="assistant",
        text=text,
        prompt_id=prompt.id if prompt else None,
    )
    return user_message, assistant_message, prompt


def _scene_prompt(state: BatchState, store: BatchStore, prefix: str) -> str:
    return (
        f"{prefix}\n\n"
        "Ask for example: “Generate a batch prompt for scene 1 with its environment "
        "and characters.”\n\n"
        + _scene_list(store, state)
    )


def _scene_list(store: BatchStore, state: BatchState) -> str:
    scenes = store.list_scenes(state.id)
    if not scenes:
        return (
            "No scenes have been resolved yet. Upload a structured script, screenplay "
            "or production-shot workbook, then run batch processing."
        )
    lines = ["Resolved scenes:"]
    for scene in scenes[:80]:
        heading = scene.scene_heading or scene.location or "untitled scene"
        details = [f"Scene {scene.scene_index}"]
        if scene.scene_key and scene.scene_key != str(scene.scene_index):
            details.append(f"id {scene.scene_key}")
        details.append(heading)
        if scene.time_of_day:
            details.append(scene.time_of_day)
        if scene.characters:
            details.append("characters: " + ", ".join(scene.characters))
        lines.append("- " + " · ".join(details))
    if len(scenes) > 80:
        lines.append(f"…and {len(scenes) - 80} more scenes.")
    return "\n".join(lines)


def _scene_summary(context) -> str:
    scene = context.scene
    lines = [
        f"Scene {scene.scene_index}"
        + (f" ({scene.scene_key})" if scene.scene_key else "")
        + (f" — {scene.scene_heading}" if scene.scene_heading else ""),
        f"Location: {scene.location or 'not specified'} · Time: {scene.time_of_day or 'not specified'}",
        "Characters: " + (", ".join(context.characters and [c.name for c in context.characters] or []) or "none linked"),
        "Environment: " + (context.environment.name if context.environment else "not resolved"),
        f"Production shots: {len(context.shots)}",
        f"Validation: {context.status}",
    ]
    if scene.description:
        lines.append(f"Action: {scene.description}")
    if context.warnings:
        lines.append("Warnings:\n" + "\n".join(f"- {warning}" for warning in context.warnings))
    if context.conflicts:
        lines.append(
            "Source conflicts:\n"
            + "\n".join(f"- {conflict.get('note') or conflict}" for conflict in context.conflicts)
        )
    lines.append("Request prompts with: “Generate a batch prompt for this scene.”")
    return "\n".join(lines)


async def _batch_summary(store: BatchStore, state: BatchState, message: str) -> str:
    assets = state.assets
    if not assets:
        return (
            "This batch has no production assets yet. Upload files into Scripts, "
            "Descriptions, References, Mastershot Excel, Mastershot Images and "
            "Production Shots Excel, then run processing."
        )
    by_kind: dict[str, int] = {}
    statuses: dict[str, int] = {}
    for asset in assets:
        by_kind[asset.kind] = by_kind.get(asset.kind, 0) + 1
        statuses[asset.processing_status] = statuses.get(asset.processing_status, 0) + 1
    scenes = store.list_scenes(state.id)
    prompts = store.list_prompts(state.id, limit=1000)
    meta = store.get_intelligence_meta(state.id)
    conflicts = meta.get("conflicts") or []

    lines = [
        f"Batch status: {state.status}",
        f"Assets: {len(assets)} — " + ", ".join(f"{key} {value}" for key, value in sorted(by_kind.items())),
        "Processing: " + ", ".join(f"{key} {value}" for key, value in sorted(statuses.items())),
        f"Resolved scenes: {len(scenes)} · characters: {len(store.list_characters(state.id))} "
        f"· environments: {len(store.list_environments(state.id))} "
        f"· production shots: {len(store.list_shots(state.id))}",
        f"Stored prompt generations: {len(prompts)}",
    ]
    if conflicts:
        lines.append(f"Source conflicts needing review: {len(conflicts)}")
    if scenes:
        lines.append("Scene selection: " + ", ".join(str(scene.scene_index) for scene in scenes[:30]))
        lines.append("Ask: “Generate a batch prompt for scene <number>.”")
    else:
        lines.append("No scenes exist yet; process the uploaded documents first.")
    lines.append(
        "Visual analysis runs locally; no multimodal model call is required for structured "
        "operations."
    )

    provider = ai.get_provider()
    if provider.configured and len(message) > 12:
        polished = await provider.summarize(
            "You are the IMG QA Batch assistant. Restate the verified facts below in at "
            "most three short sentences. Do not add any scene, character or camera detail "
            "that is not present in the facts. If information is missing, say it is missing.",
            "\n".join(lines),
        )
        if polished:
            lines.append("\n" + polished)
    return "\n".join(lines)
