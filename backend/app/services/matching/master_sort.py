"""Sort production shots against master shots with frozen CLIP scene features.

The installed CLIP ViT-B/32 ONNX model embeds each full image. OpenCV decodes
images and computes hashes; no file or folder name enters the score.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Sequence

import cv2
import numpy as np

_VIEW_WEIGHTS = np.asarray([1.0], dtype=np.float32)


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
            path = Path(value)
            raw = path.read_bytes()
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


def _features(image: np.ndarray, state: dict[str, Any]) -> np.ndarray:
    from app.services.cv import classifier

    matrix = np.asarray([classifier._image_embedding(state, image)], dtype=np.float32)
    return matrix / np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-12)


def _score(master_features: np.ndarray, shot_features: np.ndarray) -> float:
    per_view = np.sum(master_features * shot_features, axis=1)
    return float(np.dot(_VIEW_WEIGHTS, per_view))


def sort_production_shots(
    master_images: Sequence[dict[str, Any]],
    production_images: Sequence[dict[str, Any]],
    *,
    min_score: float = 0.45,
    min_margin: float = 0.025,
) -> dict[str, Any]:
    """Sort each shot by visual scene context without dropping duplicates.

    ``master_images`` items contain ``master_id`` and ``image``. Production
    items contain ``image_id`` and ``image``. ``image`` can be a path, encoded
    bytes, or an OpenCV BGR ndarray. Thresholds are caller-calibrated using
    held-out groups; this function never silently forces a weak match.
    """
    if not 1 <= len(master_images) <= 10:
        raise ValueError("master_images must contain between 1 and 10 entries")
    if not -1.0 <= min_score <= 1.0:
        raise ValueError("min_score must be between -1 and 1")
    if not 0.0 <= min_margin <= 2.0:
        raise ValueError("min_margin must be between 0 and 2")
    ids = [str(item.get("master_id", "")) for item in master_images]
    if any(not ident for ident in ids) or len(ids) != len(set(ids)):
        raise ValueError("master_id values must be nonempty and unique")

    decoded: list[dict[str, Any]] = []
    master_errors: list[dict[str, Any]] = []
    for item in master_images:
        ident = str(item["master_id"])
        image, digest, error = _decode(item.get("image"))
        record = {"kind": "master", "id": ident, "image": image, "hash": digest, "error": error}
        decoded.append(record)
        if error:
            master_errors.append({"master_id": ident, "error": error})
    shot_records: list[dict[str, Any]] = []
    for index, item in enumerate(production_images):
        ident = str(item.get("image_id", f"shot_{index + 1:04d}"))
        image, digest, error = _decode(item.get("image"))
        record = {"kind": "production", "id": ident, "index": index,
                  "image": image, "hash": digest, "error": error}
        decoded.append(record)
        shot_records.append(record)

    duplicates_by_hash: dict[str, list[dict[str, Any]]] = {}
    for record in decoded:
        if record["hash"]:
            duplicates_by_hash.setdefault(record["hash"], []).append({
                "kind": record["kind"], "id": record["id"]
            })
    duplicates = [
        {"sha256": digest, "items": rows}
        for digest, rows in duplicates_by_hash.items() if len(rows) > 1
    ]
    repeated_hashes = {row["sha256"] for row in duplicates}

    valid_masters = [record for record in decoded[:len(master_images)] if not record["error"]]
    if not valid_masters:
        return {
            "results": [{"image_id": row["id"], "master_id": None, "status": "error",
                         "score": None, "runner_up": None, "margin": None,
                         "reason": "no_usable_masters", "error": "all master images were unreadable",
                         "duplicate_group": row["hash"] if row["hash"] in repeated_hashes else None}
                        for row in shot_records],
            "duplicates": duplicates,
            "master_errors": master_errors,
            "model": "clip-vit-base-patch32-int8",
            "feature": "full-frame CLIP scene similarity",
        }

    from app.services.cv import classifier

    state = classifier._load()
    feature_cache: dict[str, np.ndarray] = {}
    for record in valid_masters + [row for row in shot_records if not row["error"]]:
        cache_key = record["hash"] or f"{record['kind']}:{record['id']}"
        if cache_key not in feature_cache:
            feature_cache[cache_key] = _features(record["image"], state)
        record["features"] = feature_cache[cache_key]

    results: list[dict[str, Any]] = []
    for row in shot_records:
        common = {"image_id": row["id"],
                  "duplicate_group": row["hash"] if row["hash"] in repeated_hashes else None}
        if row["error"]:
            results.append({**common, "master_id": None, "status": "error", "score": None,
                            "runner_up": None, "margin": None, "reason": row["error"],
                            "error": row["error"]})
            continue
        ranked = sorted(
            ((master["id"], _score(master["features"], row["features"])) for master in valid_masters),
            key=lambda pair: pair[1], reverse=True,
        )
        top_id, top_score = ranked[0]
        runner = ({"master_id": ranked[1][0], "score": round(ranked[1][1], 6)}
                  if len(ranked) > 1 else None)
        margin = top_score - ranked[1][1] if len(ranked) > 1 else None
        if top_score < min_score:
            status, selected, reason = "no_match", None, "score_below_threshold"
        elif margin is not None and margin < min_margin:
            status, selected, reason = "unsure", None, "runner_up_too_close"
        else:
            status, selected, reason = "matched", top_id, "background_context_top_and_margin_clear"
        results.append({**common, "master_id": selected, "status": status,
                        "score": round(top_score, 6), "runner_up": runner,
                        "margin": round(margin, 6) if margin is not None else None,
                        "reason": reason})
    return {
        "results": results,
        "duplicates": duplicates,
        "master_errors": master_errors,
        "model": "clip-vit-base-patch32-int8",
        "feature": "full-frame CLIP scene similarity",
    }
