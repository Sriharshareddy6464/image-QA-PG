from app.services.batches import BatchAsset, BatchEnvironment, BatchReference


def build_lines(
    environment: BatchEnvironment | None,
    references: list[BatchReference],
    assets: dict[str, BatchAsset],
    *,
    scene_location: str | None = None,
) -> list[str]:
    if environment is None:
        fallback = scene_location or "unspecified location"
        return [
            f"Environment: {fallback}",
            "Environment description: not present in the uploaded production data.",
            "Environment reference: none uploaded.",
            "Do not invent architecture, layout, lighting or atmosphere beyond the scene text.",
        ]
    lines = [f"Environment: {environment.name}"]
    if environment.description:
        lines.append(f"Description: {environment.description}")
    if environment.layout:
        lines.append(f"Layout: {environment.layout}")
    if environment.lighting:
        lines.append(f"Lighting: {environment.lighting}")
    if environment.atmosphere:
        lines.append(f"Atmosphere: {environment.atmosphere}")
    if environment.continuity_rules:
        lines.append(f"Continuity rules: {environment.continuity_rules}")
    for reference in references:
        asset = assets.get(reference.asset_id)
        filename = asset.original_filename if asset else reference.asset_id
        lines.append(
            f"Environment reference: {filename} (reference {reference.id}, asset "
            f"{reference.asset_id}) — preserve layout, materials and lighting identity."
        )
    if not references:
        lines.append(
            "Environment reference: none uploaded — follow the written environment "
            "description and do not invent a different location."
        )
    return lines
