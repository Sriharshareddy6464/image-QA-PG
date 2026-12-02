from app.services.batches import BatchAsset, BatchCharacter, BatchReference


def build_lines(
    character: BatchCharacter,
    references: list[BatchReference],
    assets: dict[str, BatchAsset],
) -> list[str]:
    lines = [f"Character: {character.name}"]
    if character.appearance:
        lines.append(f"Appearance: {character.appearance}")
    if character.costume:
        lines.append(f"Costume: {character.costume}")
    if character.accessories:
        lines.append(f"Accessories / props: {character.accessories}")
    if character.description and character.description != character.appearance:
        lines.append(f"Description: {character.description}")
    if character.continuity_rules:
        lines.append(f"Continuity rules: {character.continuity_rules}")
    for reference in references:
        asset = assets.get(reference.asset_id)
        filename = asset.original_filename if asset else reference.asset_id
        lines.append(
            f"Visual identity reference: {filename} "
            f"(reference {reference.id}, asset {reference.asset_id}) — preserve this identity "
            "exactly; do not redesign the face, hair, costume or accessories."
        )
    if not references:
        lines.append(
            "Visual identity reference: none uploaded — use the written description only; "
            "do not invent additional identity details."
        )
    return lines
