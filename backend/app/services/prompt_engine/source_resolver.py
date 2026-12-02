"""Source precedence and scene resolution against persisted production data."""

from app.services.batches import (
    BatchCharacter,
    BatchEnvironment,
    BatchReference,
    BatchScene,
    BatchShot,
    BatchStore,
)

SOURCE_PRECEDENCE = {
    "scene_structure": ("structured_script", "screenplay"),
    "narrative_actions": ("screenplay", "structured_script"),
    "character_appearance": ("character_description", "character_reference"),
    "character_visual_identity": ("character_reference", "character_description"),
    "environment_details": ("environment_description", "environment_reference"),
    "camera_framing": ("production_shots_excel", "mastershot_excel"),
    "composition_reference": ("mastershot_image", "mastershot_excel"),
}


def resolve_scene(store: BatchStore, batch_id: str, scene_ref: str) -> BatchScene | None:
    return store.get_scene(batch_id, str(scene_ref))


def resolve_characters(
    store: BatchStore, batch_id: str, scene: BatchScene
) -> list[BatchCharacter]:
    characters = store.characters_for_scene(batch_id, scene)
    if characters:
        return characters
    names = []
    for shot in store.shots_for_scene(batch_id, scene):
        for name in (shot.characters or "").split(","):
            cleaned = name.strip()
            if cleaned and cleaned.lower() not in {item.lower() for item in names}:
                names.append(cleaned)
    if not names:
        return []
    known = {character.name.strip().lower(): character for character in store.list_characters(batch_id)}
    return [known[name.lower()] for name in names if name.lower() in known]


def resolve_environment(
    store: BatchStore, batch_id: str, scene: BatchScene
) -> BatchEnvironment | None:
    return store.environment_for_scene(batch_id, scene)


def resolve_shots(store: BatchStore, batch_id: str, scene: BatchScene) -> list[BatchShot]:
    return store.shots_for_scene(batch_id, scene)


def resolve_references(
    store: BatchStore, batch_id: str, characters: list[BatchCharacter], environment: BatchEnvironment | None
) -> dict[str, list[BatchReference]]:
    result: dict[str, list[BatchReference]] = {"character": [], "environment": [], "mastershot": []}
    for character in characters:
        result["character"].extend(
            store.references_for(batch_id, "character", character.name)
        )
    if environment is not None:
        result["environment"] = store.references_for(batch_id, "environment", environment.name)
    result["mastershot"] = [
        item for item in store.list_references(batch_id) if item.entity_type == "mastershot"
    ]
    return result


def persisted_conflicts(store: BatchStore, batch_id: str) -> list[dict]:
    meta = store.get_intelligence_meta(batch_id)
    conflicts = meta.get("conflicts")
    return conflicts if isinstance(conflicts, list) else []


def source_label(kind: str | None) -> str:
    mapping = {
        "structured_script": "structured production script",
        "screenplay": "screenplay",
        "character_description": "character description",
        "environment_description": "environment description",
        "character_reference": "character reference image",
        "environment_reference": "environment reference image",
        "mastershot_excel": "mastershot workbook",
        "production_shots_excel": "production-shot workbook",
        "mastershot_image": "mastershot image",
    }
    return mapping.get(kind or "", kind or "production data")
