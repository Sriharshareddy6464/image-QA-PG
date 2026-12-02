from app.services.prompt_engine.scene_context import SceneContext

GLOBAL_RULES = (
    "Do not change character identity, facial features, hairstyles or costumes.",
    "Do not remove required accessories or specified props.",
    "Do not change the environment identity, layout or scene lighting requirements.",
    "Preserve camera instructions, framing and spatial relationships exactly as specified.",
    "Preserve the character count: do not invent additional characters and do not remove required ones.",
    "Do not introduce conflicting visual elements or a different location.",
    "Do not add text, captions, logos or watermarks.",
)


def build(context: SceneContext) -> list[str]:
    rules = list(GLOBAL_RULES)
    for character in context.characters:
        if not character.costume:
            continue
        rules.append(
            f"Costume continuity for {character.name}: {character.costume}. Do not redesign it."
        )
    for character in context.characters:
        if not character.continuity_rules:
            continue
        rules.append(f"Continuity for {character.name}: {character.continuity_rules}.")
    if context.environment is not None:
        if context.environment.lighting:
            rules.append(
                f"Lighting for {context.environment.name}: {context.environment.lighting}."
            )
        if context.environment.continuity_rules:
            rules.append(
                f"Environment continuity for {context.environment.name}: "
                f"{context.environment.continuity_rules}."
            )
    if context.characters:
        names = ", ".join(character.name for character in context.characters)
        rules.append(f"Required characters in frame: {names}.")
    if not context.shots:
        rules.append(
            "No production-shot data exists for camera placement; do not invent a shot size "
            "or angle that the production data does not specify."
        )
    return rules
