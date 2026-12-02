from app.services.prompt_engine.scene_context import SceneContext

BASE = [
    "incorrect character identity",
    "facial distortion",
    "changed hairstyle",
    "costume inconsistency",
    "missing required characters",
    "unwanted additional characters",
    "incorrect environment",
    "relocated or redesigned environment",
    "incorrect framing",
    "incorrect camera angle",
    "duplicate limbs",
    "anatomical errors",
    "unwanted props",
    "text, captions, logos or watermarks",
    "low-detail render, blur, compression artifacts",
]


def build(context: SceneContext) -> str:
    terms = list(BASE)
    for character in context.characters:
        terms.append(f"a different person than {character.name}")
        if character.costume:
            terms.append(f"{character.name} in the wrong costume")
    environment = context.environment
    if environment is not None:
        terms.append(f"a different environment than {environment.name}")
    if context.shots:
        first = context.shots[0]
        angle = (first.framing or first.shot_type or "").strip()
        if angle:
            terms.append(f"incorrect {angle} framing")
    if len(context.characters) > 1:
        terms.append("merged or duplicated bodies")
    return ", ".join(dict.fromkeys(terms))
