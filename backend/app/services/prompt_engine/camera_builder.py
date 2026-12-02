from app.services.batches import BatchShot

FRAMINGS = (
    "extreme close-up",
    "close-up",
    "medium close-up",
    "medium shot",
    "medium-wide shot",
    "wide shot",
    "extreme wide shot",
    "two-shot",
    "group shot",
    "over-the-shoulder",
    "pov",
    "high-angle",
    "low-angle",
    "eye-level",
    "profile",
)


def shot_label(shot: BatchShot) -> str:
    if shot.shot_key:
        return str(shot.shot_key)
    return f"shot {shot.shot_index}"


def resolve_camera(shot: BatchShot) -> dict:
    parts = [
        shot.shot_type,
        shot.framing,
        shot.camera_angle,
        shot.camera_position,
        shot.camera_movement,
        shot.composition,
    ]
    cleaned = [str(part).strip() for part in parts if part and str(part).strip()]
    return {
        "label": shot_label(shot),
        "camera": "; ".join(cleaned) if cleaned else "unspecified by production data",
        "framing": (shot.framing or shot.shot_type or "").strip() or None,
        "angle": (shot.camera_angle or "").strip() or None,
        "movement": (shot.camera_movement or "").strip() or None,
        "composition": (shot.composition or "").strip() or None,
        "action": (shot.action or "").strip() or None,
        "prompt_text": (shot.prompt_text or "").strip() or None,
        "source": (
            f"row {shot.source_row} ({shot.source_sheet})" if shot.source_row else None
        ),
    }


def camera_rule(camera: dict) -> str | None:
    if camera["camera"] == "unspecified by production data":
        return None
    return (
        f"Preserve the specified camera setup for {camera['label']}: {camera['camera']}."
    )


def normalize_framing(value: str | None) -> str | None:
    if not value:
        return None
    lowered = value.strip().lower().replace("_", " ")
    for framing in FRAMINGS:
        if framing in lowered:
            return framing
    return value.strip()
