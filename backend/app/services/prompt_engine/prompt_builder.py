from app.services.batches import BatchAsset, BatchShot
from app.services.prompt_engine import (
    camera_builder,
    character_builder,
    environment_builder,
    negative_prompt_builder,
    reference_builder,
    rule_builder,
)
from app.services.prompt_engine.scene_context import SceneContext

SECTION_HEADINGS = (
    "01. INSTRUCTION",
    "02. RULES & REGULATIONS",
    "03. REFERENCE LIST",
    "04. PROMPT 1",
    "05. PROMPT N",
    "06. NEGATIVE PROMPT",
)


def build(context: SceneContext) -> dict:
    sections = [
        ("01. INSTRUCTION", _instruction(context)),
        ("02. RULES & REGULATIONS", _numbered(rule_builder.build(context), "-")),
        ("03. REFERENCE LIST", reference_builder.build_section(context)),
        ("04. PROMPT 1", _prompt_block(context, context.shots[0], 1) if context.shots else _prompt_without_shots(context)),
        ("05. PROMPT N", _additional_prompts(context)),
        ("06. NEGATIVE PROMPT", negative_prompt_builder.build(context)),
    ]
    output = "\n\n".join(f"{heading}\n{body}".strip() for heading, body in sections)
    meta = {
        "status": context.status,
        "warnings": context.warnings,
        "conflicts": context.conflicts,
        "scene_index": context.scene.scene_index,
        "scene_key": context.scene.scene_key,
        "shot_count": len(context.shots),
        "character_names": [character.name for character in context.characters],
        "environment": context.environment.name if context.environment else None,
    }
    return {"output": output, "meta": meta, "sections": [heading for heading, _ in sections]}


def _instruction(context: SceneContext) -> str:
    scene = context.scene
    identity = f"Scene {scene.scene_index}"
    if scene.scene_key and scene.scene_key != str(scene.scene_index):
        identity += f" (scene id {scene.scene_key})"
    if scene.scene_heading:
        identity += f" — {scene.scene_heading}"
    location = scene.location or scene.environment_name or "location not specified"
    time_of_day = scene.time_of_day or "time of day not specified"
    shots = (
        f"{len(context.shots)} production shot(s) are defined for this scene."
        if context.shots
        else "No production-shot rows are defined for this scene."
    )
    validation = (
        f"Validation status: {context.status}."
        + (" " + " ".join(context.warnings) if context.warnings else "")
        + (
            " Source conflicts need review: "
            + "; ".join(conflict.get("note", "") for conflict in context.conflicts)
            if context.conflicts
            else ""
        )
    )
    return (
        f"{validation}\n"
        f"Generation objective: produce self-contained image-generation prompts for "
        f"{identity}, at {location} — {time_of_day}. {shots}\n"
        "Intended output: one prompt per production shot for external image-generation "
        "tools. Reference images are identity, environment and composition anchors; they "
        "are not frames to copy wholesale. The prompts below must not be combined with, or "
        "dependent on, prompts for any other scene."
    )


def _character_summary(context: SceneContext) -> str:
    if not context.characters:
        return "No named characters are linked to this scene by the production data."
    parts = []
    for character in context.characters:
        details = [character.name]
        if character.appearance:
            details.append(character.appearance)
        if character.costume:
            details.append(f"Costume: {character.costume}")
        if character.accessories:
            details.append(f"Accessories: {character.accessories}")
        parts.append(" — ".join(details))
    return "; ".join(parts)


def _environment_summary(context: SceneContext) -> str:
    environment = context.environment
    if environment is None:
        return "Environment description not present in the uploaded production data."
    details = [environment.name]
    if environment.description:
        details.append(environment.description)
    if environment.layout:
        details.append(f"Layout: {environment.layout}")
    if environment.lighting:
        details.append(f"Lighting: {environment.lighting}")
    if environment.atmosphere:
        details.append(f"Atmosphere: {environment.atmosphere}")
    return " — ".join(details)


def _prompt_block(context: SceneContext, shot: BatchShot, position: int) -> str:
    camera = camera_builder.resolve_camera(shot)
    scene = context.scene
    action = camera["action"] or scene.description or (
        "Action not described in the production data; keep the frame faithful to the scene."
    )
    lines = [
        f"Production shot {camera['label']} (shot {shot.shot_index}) for scene "
        f"{scene.scene_index}"
        + (f" — {scene.scene_heading}" if scene.scene_heading else "")
        + ".",
        f"Location and time: {scene.location or 'not specified'} — "
        f"{scene.time_of_day or 'not specified'}.",
        f"Characters: {_character_summary(context)}",
        f"Environment: {_environment_summary(context)}",
        f"Action: {action}",
        f"Camera: {camera['camera']}.",
        f"Framing: {camera['framing'] or 'not specified by production data'}.",
        f"Composition: {camera['composition'] or 'follow the mastershot reference if provided'}.",
        f"Lighting: {context.environment.lighting if context.environment and context.environment.lighting else 'not specified; follow scene and reference data'}.",
    ]
    if camera["prompt_text"]:
        lines.append(f"Production prompt notes: {camera['prompt_text']}")
    reference_names = [
        (context.assets.get(row.asset_id).original_filename if context.assets.get(row.asset_id) else row.asset_id)
        for group in ("character", "environment", "mastershot")
        for row in context.references.get(group, [])
    ]
    lines.append(
        "References: "
        + (", ".join(reference_names) if reference_names else "none supplied")
        + ". Preserve all referenced identities and compositions exactly."
    )
    lines.append(
        "Visual continuity: keep the same characters, costumes, environment layout, "
        "lighting and spatial relationships across every shot in this scene."
    )
    return "\n".join(lines)


def _prompt_without_shots(context: SceneContext) -> str:
    scene = context.scene
    return "\n".join(
        [
            f"No production-shot row is defined for scene {scene.scene_index}; this single "
            "prompt covers the scene without inventing a shot size or camera angle.",
            f"Location and time: {scene.location or 'not specified'} — "
            f"{scene.time_of_day or 'not specified'}.",
            f"Characters: {_character_summary(context)}",
            f"Environment: {_environment_summary(context)}",
            f"Action: {scene.description or 'Action not described in the production data.'}",
            "Camera: unspecified by production data.",
            "Framing: unspecified; do not force a composition the production did not define.",
            "Visual continuity: preserve the scene identity and the referenced characters.",
        ]
    )


def _additional_prompts(context: SceneContext) -> str:
    if len(context.shots) <= 1:
        return "Only one production shot is defined for this scene; no additional prompts were generated."
    blocks = []
    for position, shot in enumerate(context.shots[1:], start=2):
        blocks.append(f"PROMPT {position}\n{_prompt_block(context, shot, position)}")
    return "\n\n".join(blocks)


def _numbered(lines: list[str], prefix: str) -> str:
    return "\n".join(f"{prefix} {line}" for line in lines)
