def _center(bbox: dict) -> tuple[float, float]:
    return ((bbox["x1"] + bbox["x2"]) / 2, (bbox["y1"] + bbox["y2"]) / 2)


def _area(bbox: dict) -> float:
    return max(0.0, bbox["x2"] - bbox["x1"]) * max(0.0, bbox["y2"] - bbox["y1"])


def _iou(first: dict, second: dict) -> float:
    x1 = max(first["x1"], second["x1"])
    y1 = max(first["y1"], second["y1"])
    x2 = min(first["x2"], second["x2"])
    y2 = min(first["y2"], second["y2"])
    intersection = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    union = _area(first) + _area(second) - intersection
    return intersection / union if union else 0.0


def _relative(cx: float, cy: float) -> dict:
    horizontal = "left" if cx < 1 / 3 else "right" if cx > 2 / 3 else "center"
    vertical = "top" if cy < 1 / 3 else "bottom" if cy > 2 / 3 else "middle"
    return {"horizontal": horizontal, "vertical": vertical}


def build(detections: list[dict], width: int, height: int, *, depth: dict | None = None) -> dict:
    regions: list[dict] = []
    for index, detection in enumerate(detections):
        bbox = detection.get("bbox") or {}
        if not bbox:
            continue
        cx, cy = _center(bbox)
        area_ratio = _area(bbox)
        regions.append(
            {
                "detection_index": index,
                "detection_id": detection.get("detection_id"),
                "class": detection.get("class"),
                "confidence": detection.get("confidence"),
                "bbox": bbox,
                "center": {"x": round(cx, 4), "y": round(cy, 4)},
                "position": _relative(cx, cy),
                "area_ratio": round(area_ratio, 4),
                "scale_hint": (
                    "dominant_subject"
                    if area_ratio > 0.18
                    else "medium_subject"
                    if area_ratio > 0.06
                    else "small_subject"
                ),
            }
        )

    overlaps: list[dict] = []
    for first_index in range(len(detections)):
        for second_index in range(first_index + 1, len(detections)):
            first = detections[first_index].get("bbox") or {}
            second = detections[second_index].get("bbox") or {}
            if not first or not second:
                continue
            value = _iou(first, second)
            if value > 0.02:
                overlaps.append(
                    {
                        "first": first_index,
                        "second": second_index,
                        "iou": round(value, 4),
                        "occlusion_estimate": "possible" if value > 0.25 else "low",
                    }
                )

    return {
        "coordinate_space": "normalized_2d",
        "image": {"width": width, "height": height, "metric_xyz": False},
        "regions": regions[:80],
        "overlaps": overlaps[:80],
        "depth": depth
        or {
            "status": "disabled",
            "note": "2D geometry only; no metric depth is inferred.",
        },
    }
