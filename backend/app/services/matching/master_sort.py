"""Sort images by visible background color after masking YOLOX person boxes."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Sequence

import cv2
import numpy as np

from app.services.cv import detector

DEFAULT_MIN_SCORE = 0.88
DEFAULT_MIN_MARGIN = 0.015
PERSON_BOX_GROWTH = 0.10
MIN_BACKGROUND_FRACTION = 0.15
_WALL_FRACTION = 0.70
_WALL_WEIGHT = 0.75


def _decode(value: Any) -> tuple[np.ndarray | None, str | None, str | None]:
    """Decode a path, encoded bytes, or BGR ndarray and compute exact-byte key."""
    try:
        if isinstance(value, np.ndarray):
            if value.ndim != 3 or value.shape[2] != 3 or value.size == 0:
                return None, None, "expected a nonempty BGR color image"
            image = np.ascontiguousarray(value)
            raw = image.tobytes()
            digest = hashlib.sha256(str(image.shape).encode("ascii") + raw).hexdigest()
        elif isinstance(value, (str, Path)):
            raw = Path(value).read_bytes()
            image = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
            digest = hashlib.sha256(raw).hexdigest()
        elif isinstance(value, (bytes, bytearray, memoryview)):
            raw = bytes(value)
            image = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
            digest = hashlib.sha256(raw).hexdigest()
        else:
            return None, None, "image must be a path, encoded bytes, or BGR ndarray"
    except Exception as exc:
        return None, None, f"read_error: {exc.__class__.__name__}: {str(exc)[:160]}"
    if image is None or image.size == 0:
        return None, digest, "decode_error: OpenCV could not read the image"
    return image, digest, None


def _person_mask(image: np.ndarray, detections: list[dict[str, Any]]) -> np.ndarray:
    """Mask slightly expanded source-pixel boxes for YOLOX person detections."""
    height, width = image.shape[:2]
    mask = np.zeros((height, width), dtype=np.uint8)
    for item in detections:
        if str(item.get("class", "")).casefold() != "person":
            continue
        box = item.get("bbox_source_pixels")
        if not isinstance(box, (list, tuple)) or len(box) != 4:
            continue
        try:
            x1, y1, x2, y2 = (float(value) for value in box)
        except (TypeError, ValueError):
            continue
        if not np.isfinite([x1, y1, x2, y2]).all() or x2 <= x1 or y2 <= y1:
            continue
        grow_x = (x2 - x1) * PERSON_BOX_GROWTH
        grow_y = (y2 - y1) * PERSON_BOX_GROWTH
        left = max(0, int(np.floor(x1 - grow_x)))
        top = max(0, int(np.floor(y1 - grow_y)))
        right = min(width, int(np.ceil(x2 + grow_x)))
        bottom = min(height, int(np.ceil(y2 + grow_y)))
        if right > left and bottom > top:
            mask[top:bottom, left:right] = 255
    return mask


def _lab_histogram(image: np.ndarray, mask: np.ndarray, y0: float, y1: float) -> np.ndarray | None:
    """Return an L/a/b Hellinger histogram over unmasked pixels in a frame band."""
    height = image.shape[0]
    top = int(round(height * y0))
    bottom = max(top + 1, int(round(height * y1)))
    region_mask = mask[top:bottom]
    pixels = cv2.cvtColor(image[top:bottom], cv2.COLOR_BGR2LAB)[region_mask == 0]
    if len(pixels) < 64:
        return None
    dimensions = (16, 8, 8)
    parts = []
    for channel, bins in enumerate(dimensions):
        counts = np.histogram(pixels[:, channel], bins=bins, range=(0, 256))[0]
        distribution = counts.astype(np.float32) / max(float(counts.sum()), 1.0)
        parts.append(np.sqrt(distribution))
    vector = np.concatenate(parts).astype(np.float32)
    return vector / max(float(np.linalg.norm(vector)), 1e-12)


def _background_features(image: np.ndarray) -> tuple[tuple[np.ndarray | None, np.ndarray | None] | None,
                                                         float, str | None]:
    """Detect people, mask grown boxes, and characterize only remaining Lab pixels."""
    try:
        result = detector.detect(image)
    except Exception as exc:
        return None, 0.0, f"person_detection_error: {type(exc).__name__}: {str(exc)[:120]}"
    if result.get("status") != "ok":
        detail = result.get("error") or result.get("status") or "unknown detector error"
        return None, 0.0, f"person_detection_unavailable: {str(detail)[:140]}"
    person_mask = _person_mask(image, result.get("detections") or [])
    background_fraction = 1.0 - float(np.count_nonzero(person_mask)) / float(person_mask.size)
    if background_fraction < MIN_BACKGROUND_FRACTION:
        return None, background_fraction, "too_little_background"
    wall = _lab_histogram(image, person_mask, 0.0, _WALL_FRACTION)
    floor = _lab_histogram(image, person_mask, _WALL_FRACTION, 1.0)
    if wall is None and floor is None:
        return None, background_fraction, "too_little_background"
    return (wall, floor), background_fraction, None


def _similarity(first: tuple[np.ndarray | None, np.ndarray | None],
                second: tuple[np.ndarray | None, np.ndarray | None]) -> float:
    """Compare 70% wall and 30% floor background histograms in Lab space."""
    wall_a, floor_a = first
    wall_b, floor_b = second
    if wall_a is not None and wall_b is not None:
        wall_score = float(np.dot(wall_a, wall_b))
    else:
        wall_score = None
    if floor_a is not None and floor_b is not None:
        floor_score = float(np.dot(floor_a, floor_b))
    else:
        floor_score = None
    if wall_score is None:
        return floor_score if floor_score is not None else 0.0
    if floor_score is None:
        return wall_score
    return _WALL_WEIGHT * wall_score + (1.0 - _WALL_WEIGHT) * floor_score


def prepare_master_features(
    master_images: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """Decode and characterize masters once for a sequence of shot comparisons."""
    if not 1 <= len(master_images) <= 10:
        raise ValueError("master_images must contain between 1 and 10 entries")
    ids = [str(item.get("master_id", "")) for item in master_images]
    if any(not ident for ident in ids) or len(ids) != len(set(ids)):
        raise ValueError("master_id values must be nonempty and unique")
    decoded = []
    master_errors = []
    for item in master_images:
        ident = str(item["master_id"])
        image, digest, error = _decode(item.get("image"))
        row = {"kind": "master", "id": ident, "image": image, "hash": digest, "error": error}
        if error:
            row["features"] = None
        else:
            features, fraction, error = _background_features(image)
            row["features"] = features
            row["background_fraction"] = fraction
            row["error"] = error
        if row["error"]:
            master_errors.append({"master_id": ident, "error": row["error"]})
        decoded.append(row)
    return {
        "decoded": decoded,
        "valid_masters": [row for row in decoded if row.get("features") is not None],
        "master_errors": master_errors,
    }


def sort_shot_with_master_features(
    master_features: dict[str, Any],
    image: Any,
    image_id: str,
    *,
    min_score: float = DEFAULT_MIN_SCORE,
    min_margin: float = DEFAULT_MIN_MARGIN,
) -> dict[str, Any]:
    """Sort one shot against a previously prepared master feature index."""
    row_image, digest, error = _decode(image)
    common = {"image_id": str(image_id), "duplicate_group": None}
    if error:
        return {**common, "master_id": None, "status": "error", "score": None,
                "runner_up": None, "margin": None, "reason": error, "error": error}
    features, fraction, error = _background_features(row_image)
    if error:
        return {**common, "master_id": None, "status": "unsure", "score": None,
                "runner_up": None, "margin": None, "reason": error,
                "background_fraction": round(fraction, 6)}
    valid_masters = master_features["valid_masters"]
    if not valid_masters:
        return {**common, "master_id": None, "status": "unsure", "score": None,
                "runner_up": None, "margin": None,
                "reason": "no_usable_master_background", "background_fraction": round(fraction, 6)}
    ranked = sorted(
        ((master["id"], _similarity(master["features"], features)) for master in valid_masters),
        key=lambda item: item[1], reverse=True,
    )
    top_id, top_score = ranked[0]
    runner = ({"master_id": ranked[1][0], "score": round(ranked[1][1], 6)}
              if len(ranked) > 1 else None)
    margin = top_score - ranked[1][1] if len(ranked) > 1 else None
    if top_score < min_score:
        status, selected, reason = "no_match", None, "background_score_below_threshold"
    elif margin is not None and margin < min_margin:
        status, selected, reason = "unsure", None, "background_runner_up_too_close"
    else:
        status, selected, reason = "matched", top_id, "background_lab_top_and_margin_clear"
    return {**common, "master_id": selected, "status": status, "score": round(top_score, 6),
            "runner_up": runner, "margin": round(margin, 6) if margin is not None else None,
            "reason": reason, "background_fraction": round(fraction, 6)}


def sort_production_shots(
    master_images: Sequence[dict[str, Any]],
    production_images: Sequence[dict[str, Any]],
    *,
    min_score: float = DEFAULT_MIN_SCORE,
    min_margin: float = DEFAULT_MIN_MARGIN,
) -> dict[str, Any]:
    """Sort production shots by Lab color of the background outside YOLOX people.

    ``master_images`` items contain ``master_id`` and ``image``. Production
    items contain ``image_id`` and ``image``. ``image`` can be a path, encoded
    bytes, or an OpenCV BGR ndarray. Faces and clothing inside grown YOLOX
    person boxes never contribute to the score.
    """
    if not 1 <= len(master_images) <= 10:
        raise ValueError("master_images must contain between 1 and 10 entries")
    if not 0.0 <= min_score <= 1.0:
        raise ValueError("min_score must be between 0 and 1")
    if not 0.0 <= min_margin <= 1.0:
        raise ValueError("min_margin must be between 0 and 1")
    ids = [str(item.get("master_id", "")) for item in master_images]
    if any(not ident for ident in ids) or len(ids) != len(set(ids)):
        raise ValueError("master_id values must be nonempty and unique")

    master_features = prepare_master_features(master_images)
    decoded = master_features["decoded"]
    shots: list[dict[str, Any]] = []
    for index, item in enumerate(production_images):
        ident = str(item.get("image_id", f"shot_{index + 1:04d}"))
        image, digest, error = _decode(item.get("image"))
        shots.append({"kind": "production", "id": ident, "image": image,
                      "hash": digest, "error": error})

    by_hash: dict[str, list[dict[str, str]]] = {}
    for row in decoded + shots:
        if row["hash"]:
            by_hash.setdefault(row["hash"], []).append({"kind": row["kind"], "id": row["id"]})
    duplicates = [{"sha256": digest, "items": rows}
                  for digest, rows in by_hash.items() if len(rows) > 1]
    repeated = {item["sha256"] for item in duplicates}

    master_errors = master_features["master_errors"]

    results = []
    for row in shots:
        common = {"image_id": row["id"],
                  "duplicate_group": row["hash"] if row["hash"] in repeated else None}
        sorted_result = sort_shot_with_master_features(
            master_features, row["image"], row["id"], min_score=min_score, min_margin=min_margin
        )
        results.append({**sorted_result, "duplicate_group": common["duplicate_group"]})

    return {
        "results": results,
        "duplicates": duplicates,
        "master_errors": master_errors,
        "model": "yolox-nano-onnx-person-mask + opencv-lab-histogram",
        "feature": "person-masked Lab wall/floor histograms (75% wall, 25% floor)",
        "thresholds": {"min_score": min_score, "min_margin": min_margin},
    }
