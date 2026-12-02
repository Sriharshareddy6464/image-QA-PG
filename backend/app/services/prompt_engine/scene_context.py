from dataclasses import dataclass, field

from app.services.batches import (
    BatchAsset,
    BatchCharacter,
    BatchEnvironment,
    BatchReference,
    BatchScene,
    BatchShot,
    BatchStore,
)
from app.services.prompt_engine import source_resolver


@dataclass
class SceneContext:
    batch_id: str
    scene: BatchScene
    characters: list[BatchCharacter]
    environment: BatchEnvironment | None
    shots: list[BatchShot]
    references: dict[str, list[BatchReference]]
    assets: dict[str, BatchAsset]
    conflicts: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    status: str = "PASS"


def build_context(store: BatchStore, batch_id: str, scene_ref: str) -> SceneContext | None:
    scene = source_resolver.resolve_scene(store, batch_id, scene_ref)
    if scene is None:
        return None
    characters = source_resolver.resolve_characters(store, batch_id, scene)
    environment = source_resolver.resolve_environment(store, batch_id, scene)
    shots = source_resolver.resolve_shots(store, batch_id, scene)
    references = source_resolver.resolve_references(store, batch_id, characters, environment)
    assets = {asset.id: asset for asset in store.list_assets(batch_id)}
    conflicts = source_resolver.persisted_conflicts(store, batch_id)

    warnings: list[str] = []
    if not characters:
        warnings.append("No characters are linked to this scene in the production data.")
    if environment is None:
        warnings.append("No environment description matches this scene.")
    if not shots:
        warnings.append(
            "No production-shot rows match this scene; camera and framing are unspecified."
        )
    for character in characters:
        refs = [item for item in references["character"] if item.entity_name == character.name]
        if not refs:
            warnings.append(f"No reference image is linked to {character.name}.")
    if environment is not None and not references["environment"]:
        warnings.append(f"No reference image is linked to {environment.name}.")
    if not references["mastershot"]:
        warnings.append("No mastershot composition image is available.")

    relevant_conflicts = [
        conflict
        for conflict in conflicts
        if conflict.get("scene_index") in (None, scene.scene_index)
    ]
    if relevant_conflicts:
        status = "NEEDS_REVIEW"
    elif warnings:
        status = "WARNING"
    else:
        status = "PASS"

    return SceneContext(
        batch_id=batch_id,
        scene=scene,
        characters=characters,
        environment=environment,
        shots=shots,
        references=references,
        assets=assets,
        conflicts=relevant_conflicts,
        warnings=warnings,
        status=status,
    )
