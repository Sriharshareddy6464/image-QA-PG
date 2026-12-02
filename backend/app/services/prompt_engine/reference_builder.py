from app.services.batches import BatchAsset, BatchReference
from app.services.prompt_engine.scene_context import SceneContext

PURPOSE = {
    "character": "Preserve character identity, face, hair, costume and accessories.",
    "environment": "Preserve environment layout, materials, lighting and atmosphere.",
    "mastershot": "Preserve composition, camera angle and framing of the mastershot.",
}


def build_rows(context: SceneContext) -> list[dict]:
    rows: list[dict] = []
    for group, references in context.references.items():
        for reference in references:
            asset = context.assets.get(reference.asset_id)
            rows.append(
                {
                    "reference_id": reference.id,
                    "asset_id": reference.asset_id,
                    "filename": asset.original_filename if asset else reference.asset_id,
                    "category": group,
                    "entity": reference.entity_name or reference.entity_type,
                    "mime_type": asset.mime_type if asset else None,
                    "purpose": PURPOSE.get(group, "Preserve the referenced visual identity."),
                    "instruction": _instruction(group, reference),
                }
            )
    return rows


def _instruction(group: str, reference: BatchReference) -> str:
    if group == "character":
        return (
            f"Use this image as the identity anchor for {reference.entity_name or 'the character'}. "
            "Do not change facial features, hairstyle, costume or required accessories."
        )
    if group == "environment":
        return (
            f"Use this image as the environment anchor for {reference.entity_name or 'the location'}. "
            "Do not relocate the scene or change the layout."
        )
    return (
        "Use this image for composition and camera framing only; it is not a character "
        "identity reference."
    )


def build_section(context: SceneContext) -> str:
    rows = build_rows(context)
    if not rows:
        return (
            "No reference images are attached to this scene. The prompt relies on the "
            "written production data only; the destination tool receives no reference files."
        )
    lines = []
    for row in rows:
        lines.append(
            f"- {row['reference_id']} · {row['filename']} · {row['category']} reference "
            f"for {row['entity']} · asset {row['asset_id']}"
        )
        lines.append(f"  Purpose: {row['purpose']}")
        lines.append(f"  Instruction: {row['instruction']}")
    return "\n".join(lines)
