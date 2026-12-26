"""Read-only real-image benchmark for background-only master-shot sorting."""

from __future__ import annotations

import argparse
import hashlib
import sys
import time
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.services.cv import classifier, detector  # noqa: E402
from app.services.matching.master_sort import (  # noqa: E402
    DEFAULT_MIN_MARGIN,
    DEFAULT_MIN_SCORE,
    PERSON_BOX_GROWTH,
    _lab_histogram,
    _person_mask,
    sort_production_shots,
)

DATA_ROOT = Path(r"C:\Users\Sriharsha\Clients\fastpace\img-qa\dataset\testing files")
PRODUCTION_ROOT = DATA_ROOT / "prodution shots"
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
EXPECTED = ("student_side", "teacher_side", "no_match")
PREDICTED = (*EXPECTED, "unsure")


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_image(path: Path) -> np.ndarray:
    return cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)


def answer_for(path: Path) -> str:
    folder = path.parent.name.casefold()
    if folder == "visual inserts":
        return "no_match"
    if folder == "teacher_s images":
        return "teacher_side"
    return "student_side"


def group_for(path: Path, digest: str) -> str:
    """Keep common shot-version suffixes and exact duplicates in one group."""
    import re

    stem = path.stem.casefold().replace("_", " ").replace("-", " ")
    stem = re.sub(r"\(\s*\d+\s*\)", " ", stem)
    stem = re.sub(r"\b(?:v\s*\d+|up|new|updated|final|copy)\b", " ", stem)
    stem = re.sub(r"(?<=\d)\.\d+(?=\s|$)", " ", stem)
    stem = " ".join(re.sub(r"[^a-z0-9]+", " ", stem).split())
    return f"hash:{digest}" if not stem else stem


def perceptual_hash(image: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(cv2.resize(image, (32, 32)), cv2.COLOR_BGR2GRAY)
    low = cv2.dct(gray.astype(np.float32))[:8, :8].reshape(-1)[1:]
    return low > np.median(low)


def copied_master(image: np.ndarray, masters: list[tuple[Path, np.ndarray, np.ndarray]]) -> tuple[bool, str | None]:
    """Identify upscaled master copies by perceptual hash plus pixel corroboration."""
    current_hash = perceptual_hash(image)
    current_small = cv2.resize(image, (256, 256)).astype(np.float32)
    for master_path, master, master_hash in masters:
        distance = int(np.count_nonzero(current_hash != master_hash))
        if distance > 4:
            continue
        master_small = cv2.resize(master, (256, 256)).astype(np.float32)
        mse = float(np.mean((current_small - master_small) ** 2))
        if mse <= 400.0:
            return True, f"{master_path.name} (pHash distance={distance}, MSE={mse:.1f})"
    return False, None


def _unit_hist_similarity(a: np.ndarray | None, b: np.ndarray | None) -> float:
    return float(np.dot(a, b)) if a is not None and b is not None else 0.0


def _orb_features(image: np.ndarray, mask: np.ndarray):
    scale = min(1.0, 800.0 / max(image.shape[:2]))
    size = (max(1, round(image.shape[1] * scale)), max(1, round(image.shape[0] * scale)))
    gray = cv2.cvtColor(cv2.resize(image, size), cv2.COLOR_BGR2GRAY)
    small_mask = cv2.resize(mask, size, interpolation=cv2.INTER_NEAREST)
    return cv2.ORB_create(nfeatures=500, fastThreshold=12).detectAndCompute(
        gray, cv2.bitwise_not(small_mask)
    )


def _orb_ransac_score(first, second) -> float:
    key_a, desc_a = first
    key_b, desc_b = second
    if desc_a is None or desc_b is None or min(len(desc_a), len(desc_b)) < 4:
        return 0.0
    pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(desc_a, desc_b, k=2)
    good = [a for a, b in pairs if a.distance < 0.75 * b.distance]
    if len(good) < 4:
        return 0.0
    src = np.float32([key_a[item.queryIdx].pt for item in good]).reshape(-1, 1, 2)
    dst = np.float32([key_b[item.trainIdx].pt for item in good]).reshape(-1, 1, 2)
    _, inliers = cv2.findHomography(src, dst, cv2.RANSAC, 5.0)
    return float(inliers.sum() / min(len(desc_a), len(desc_b))) if inliers is not None else 0.0


def _background_signal_features(image: np.ndarray) -> dict:
    detection = detector.detect(image)
    if detection.get("status") != "ok":
        return {"error": detection.get("error") or detection.get("status") or "detector unavailable"}
    person_mask = _person_mask(image, detection.get("detections") or [])
    fraction = 1.0 - float(np.count_nonzero(person_mask)) / float(person_mask.size)
    small_scale = min(1.0, 768.0 / max(image.shape[:2]))
    small_size = (max(1, round(image.shape[1] * small_scale)),
                  max(1, round(image.shape[0] * small_scale)))
    small = cv2.resize(image, small_size)
    small_mask = cv2.resize(person_mask, small_size, interpolation=cv2.INTER_NEAREST)
    background = cv2.inpaint(small, small_mask, 5, cv2.INPAINT_TELEA) if np.any(small_mask) else small
    state = classifier._load()
    clip_vector = classifier._image_embedding(state, background)
    wall = _lab_histogram(image, person_mask, 0.0, 0.70)
    floor = _lab_histogram(image, person_mask, 0.70, 1.0)
    return {
        "clip_bg": clip_vector / max(float(np.linalg.norm(clip_vector)), 1e-12),
        "lab_global": _lab_histogram(image, person_mask, 0.0, 1.0),
        "lab_wall": wall,
        "lab_floor": floor,
        "orb": _orb_features(image, person_mask),
        "background_fraction": fraction,
    }


def _signal_score(name: str, first: dict, second: dict) -> float:
    if name == "clip_bg":
        return float(np.dot(first[name], second[name]))
    if name == "lab_global":
        return _unit_hist_similarity(first[name], second[name])
    if name == "lab_wall_floor":
        wall = _unit_hist_similarity(first["lab_wall"], second["lab_wall"])
        floor = _unit_hist_similarity(first["lab_floor"], second["lab_floor"])
        if first["lab_wall"] is None or second["lab_wall"] is None:
            return floor
        if first["lab_floor"] is None or second["lab_floor"] is None:
            return wall
        return 0.75 * wall + 0.25 * floor
    return _orb_ransac_score(first["orb"], second["orb"])


def _decision(row: dict, threshold: float, margin_threshold: float) -> str:
    if row["score"] < threshold:
        return "no_match"
    if row["margin"] < margin_threshold:
        return "unsure"
    return row["raw_master"]


def _metrics(rows: list[dict], threshold: float, margin_threshold: float) -> dict:
    confusion = {truth: Counter() for truth in EXPECTED}
    right = wrong = unsure = no_match = 0
    wrong_rows = []
    unsure_rows = []
    for row in rows:
        prediction = _decision(row, threshold, margin_threshold)
        confusion[row["expected"]][prediction] += 1
        if prediction == "unsure":
            unsure += 1
            unsure_rows.append(row)
        elif prediction == "no_match":
            no_match += 1
            if row["expected"] == "no_match":
                right += 1
            else:
                wrong += 1
                wrong_rows.append((row, prediction))
        elif prediction == row["expected"]:
            right += 1
        else:
            wrong += 1
            wrong_rows.append((row, prediction))
    return {"total": len(rows), "right": right, "wrong": wrong, "unsure": unsure,
            "no_match": no_match, "confusion": confusion,
            "wrong_rows": wrong_rows, "unsure_rows": unsure_rows}


def _tune(rows: list[dict]) -> tuple[float, float]:
    scores = {round(float(row["score"]), 5) for row in rows}
    scores.update({0.55, 0.65, 0.75, 0.8, 0.85, 0.88, 0.9, 0.92, 0.95})
    margins = {round(float(row["margin"]), 5) for row in rows}
    margins.update({0.0, 0.002, 0.005, 0.01, 0.02, 0.03, 0.05, 0.08})
    return max(
        ((
            _balanced_accuracy(rows, score, margin),
            _metrics(rows, score, margin)["right"] / max(1, len(rows)),
            -_metrics(rows, score, margin)["unsure"], score, margin,
        ) for score in scores for margin in margins)
    )[-2:]


def _balanced_accuracy(rows: list[dict], threshold: float, margin: float) -> float:
    report = _metrics(rows, threshold, margin)
    values = []
    for label in EXPECTED:
        total = sum(report["confusion"][label].values())
        if total:
            values.append(report["confusion"][label][label] / total)
    return sum(values) / len(values) if values else 0.0


def _copy_patch(background: np.ndarray, source: np.ndarray, box: list[float]) -> np.ndarray:
    """Make one in-memory swapped-person composite from a detector box crop."""
    h, w = source.shape[:2]
    x1, y1, x2, y2 = box
    gx, gy = (x2 - x1) * PERSON_BOX_GROWTH, (y2 - y1) * PERSON_BOX_GROWTH
    left, top = max(0, int(x1 - gx)), max(0, int(y1 - gy))
    right, bottom = min(w, int(x2 + gx)), min(h, int(y2 + gy))
    patch = source[top:bottom, left:right]
    if patch.size == 0:
        return background.copy()
    target_h, target_w = background.shape[:2]
    scale = min(1.0, (target_h * 0.48) / patch.shape[0], (target_w * 0.48) / patch.shape[1])
    patch = cv2.resize(patch, (max(1, round(patch.shape[1] * scale)),
                               max(1, round(patch.shape[0] * scale))))
    output = background.copy()
    x = max(0, min(target_w - patch.shape[1], (target_w - patch.shape[1]) // 2))
    y = max(0, min(target_h - patch.shape[0], (target_h - patch.shape[0]) // 2))
    output[y:y + patch.shape[0], x:x + patch.shape[1]] = patch
    return output


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", type=Path, default=DATA_ROOT)
    args = parser.parse_args()
    data_root = args.data_root
    production_root = data_root / "prodution shots"
    master_paths = sorted((p for p in (data_root / "mastershots").iterdir()
                           if p.suffix.lower() in IMAGE_EXTENSIONS), key=lambda p: p.name.casefold())
    environment_paths = sorted((p for p in (data_root / "char & env" / "environment").iterdir()
                                if p.suffix.lower() in IMAGE_EXTENSIONS), key=lambda p: p.name.casefold())
    production_paths = sorted((p for p in production_root.rglob("*")
                               if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS),
                              key=lambda p: (p.parent.name.casefold(), p.name.casefold()))
    if len(master_paths) != 2 or len(environment_paths) != 2:
        raise SystemExit(f"expected two shot masters and two environment masters; found "
                         f"{len(master_paths)} and {len(environment_paths)}")
    master_images = [(p, read_image(p), perceptual_hash(read_image(p))) for p in master_paths]
    env_images = [(p, read_image(p), perceptual_hash(read_image(p))) for p in environment_paths]
    excluded = []
    production_rows = []
    for path in production_paths:
        image = read_image(path)
        is_copy, match = copied_master(image, master_images)
        if is_copy:
            excluded.append((path, match))
            continue
        digest = file_hash(path)
        production_rows.append({"path": path, "image": image, "id": f"prod_{len(production_rows)+1:04d}",
                                "hash": digest, "group": group_for(path, digest),
                                "expected": answer_for(path)})

    group_names = sorted({row["group"] for row in production_rows})
    tune_groups = {group for group in group_names
                   if int(hashlib.sha256(group.encode()).hexdigest()[-1], 16) % 2 == 0}
    if len(tune_groups) == len(group_names) and group_names:
        tune_groups.remove(group_names[-1])
    test_groups = set(group_names) - tune_groups
    tune_rows = [row for row in production_rows if row["group"] in tune_groups]
    test_rows = [row for row in production_rows if row["group"] in test_groups]

    # Precompute person-masked background measurements once, all in memory.
    feature_cache: dict[str, dict] = {}
    for row in production_rows:
        key = row["hash"]
        if key not in feature_cache:
            feature_cache[key] = _background_signal_features(row["image"])
        row["features"] = feature_cache[key]
    reference_sets = {
        "two_master_shots": [(p, im) for p, im, _ in master_images],
        "empty_rooms": [(p, im) for p, im, _ in env_images],
    }
    ref_features = {}
    for set_name, references in reference_sets.items():
        ref_features[set_name] = []
        for path, image in references:
            key = file_hash(path)
            if key not in feature_cache:
                feature_cache[key] = _background_signal_features(image)
            ref_features[set_name].append(feature_cache[key])

    print(f"production_files={len(production_paths)} scored_files={len(production_rows)} "
          f"perceptual_master_copies_excluded={len(excluded)} "
          f"groups={len(group_names)} tune_groups={len(tune_groups)} test_groups={len(test_groups)} "
          f"tune_images={len(tune_rows)} test_images={len(test_rows)}")
    print("excluded master copies (pHash <= 4 bits and resized MSE <= 400; no name rule):")
    for path, match in excluded:
        print(f"  {path.relative_to(production_root)} | near {match}")

    signal_names = ("clip_bg", "lab_global", "orb_ransac", "lab_wall_floor")
    for set_name, references in reference_sets.items():
        refs = ref_features[set_name]
        rows = []
        for row in production_rows:
            if row["features"].get("error"):
                continue
            for signal in signal_names:
                vals = [_signal_score(signal, master_features, row["features"]) for master_features in refs]
                order = np.argsort(vals)[::-1]
                row.setdefault("signals", {})[set_name, signal] = {
                    "raw_master": ("student_side", "teacher_side")[int(order[0])],
                    "score": float(vals[int(order[0])]),
                    "margin": float(vals[int(order[0])] - vals[int(order[1])]),
                }
            rows.append(row)
        train = [row for row in rows if row["group"] in tune_groups]
        test = [row for row in rows if row["group"] in test_groups]
        print(f"\n{set_name} signal comparison (thresholds selected on tune groups; held-out below):")
        for signal in signal_names:
            candidate_train = [{**row, **row["signals"][set_name, signal]} for row in train]
            candidate_test = [{**row, **row["signals"][set_name, signal]} for row in test]
            threshold, margin = _tune(candidate_train)
            report = _metrics(candidate_test, threshold, margin)
            print(f"  {signal}: tune_limits={threshold:.5f}/{margin:.5f} "
                  f"heldout right={report['right']} wrong={report['wrong']} "
                  f"unsure={report['unsure']} no_match={report['no_match']} total={report['total']}")

        # Evaluate the actual service with the one shared, non-tuned default.
        started = time.perf_counter()
        master_inputs = [{"master_id": "student_side", "image": references[0][1]},
                         {"master_id": "teacher_side", "image": references[1][1]}]
        results = sort_production_shots(
            master_inputs,
            [{"image_id": row["id"], "image": row["path"]} for row in production_rows],
        )
        elapsed = time.perf_counter() - started
        output_by_id = {row["image_id"]: row for row in results["results"]}
        service_rows = []
        for source in production_rows:
            output = output_by_id[source["id"]]
            prediction = output["master_id"] if output["status"] == "matched" else output["status"]
            service_rows.append({**source, "prediction": prediction, "output": output})
        print(f"\n{set_name} service (shared defaults {DEFAULT_MIN_SCORE:.3f}/"
              f"{DEFAULT_MIN_MARGIN:.3f}; CPU seconds/image={elapsed / max(1, len(production_rows)):.5f}):")
        for label, subset in (("ALL", service_rows),
                              ("HELD-OUT", [row for row in service_rows if row["group"] in test_groups])):
            confusion = {truth: Counter() for truth in EXPECTED}
            right = wrong = unsure = no_match = 0
            for row in subset:
                pred = row["prediction"]
                confusion[row["expected"]][pred] += 1
                if pred == "unsure": unsure += 1
                elif pred == "no_match":
                    no_match += 1
                    if row["expected"] == "no_match": right += 1
                    else: wrong += 1
                elif pred == row["expected"]: right += 1
                else: wrong += 1
            print(f"  {label}: right={right} wrong={wrong} unsure={unsure} "
                  f"no_match={no_match} total={len(subset)}")
            print("  expected\\predicted | " + " | ".join(PREDICTED))
            for truth in EXPECTED:
                print("  " + truth + " | " + " | ".join(str(confusion[truth][p]) for p in PREDICTED))
            if label == "HELD-OUT":
                print("  wrong files:")
                for row in subset:
                    output = row["output"]
                    pred = row["prediction"]
                    if pred not in (row["expected"], "unsure"):
                        print(f"    {row['path'].relative_to(production_root)} | expected={row['expected']} "
                              f"predicted={pred} score={output['score']} margin={output['margin']} "
                              f"reason={output['reason']}")
                print("  unsure files:")
                for row in subset:
                    if row["prediction"] == "unsure":
                        output = row["output"]
                        print(f"    {row['path'].relative_to(production_root)} | "
                              f"reason={output['reason']} background_fraction="
                              f"{output.get('background_fraction')}")
        print(f"  exact_duplicate_groups_reported={len(results['duplicates'])}")

    # In-memory swap check: one detected person's grown-box crop over the
    # opposite empty-room background, then run the same public service.
    print("\nswap test (one detected-person crop over opposite empty-room background):")
    student_env, teacher_env = env_images[0][1], env_images[1][1]
    swaps = []
    seen_groups = set()
    for row in production_rows:
        if row["expected"] == "no_match" or row["group"] in seen_groups:
            continue
        seen_groups.add(row["group"])
        detection = detector.detect(row["image"])
        boxes = [item.get("bbox_source_pixels") for item in detection.get("detections", [])
                 if item.get("class") == "person" and item.get("bbox_source_pixels")]
        if not boxes:
            continue
        # Largest detected person crop gives a clear but bounded counterfactual.
        box = max(boxes, key=lambda b: max(0, b[2] - b[0]) * max(0, b[3] - b[1]))
        destination = teacher_env if row["expected"] == "student_side" else student_env
        intended = "teacher_side" if row["expected"] == "student_side" else "student_side"
        composite = _copy_patch(destination, row["image"], box)
        swaps.append({"image_id": f"swap_{len(swaps)+1:03d}", "image": composite,
                      "source": row["path"], "expected": intended})
    swap_results = sort_production_shots(
        [{"master_id": "student_side", "image": student_env},
         {"master_id": "teacher_side", "image": teacher_env}],
        [{"image_id": row["image_id"], "image": row["image"]} for row in swaps],
    )
    by_swap = {row["image_id"]: row for row in swap_results["results"]}
    right = wrong = unsure = 0
    for source in swaps:
        result = by_swap[source["image_id"]]
        pred = result["master_id"] if result["status"] == "matched" else result["status"]
        if pred == source["expected"]:
            right += 1
        elif pred == "unsure":
            unsure += 1
            print(f"  unsure {source['source'].relative_to(production_root)} | "
                  f"reason={result['reason']}")
        else:
            wrong += 1
            print(f"  wrong {source['source'].relative_to(production_root)} | "
                  f"expected={source['expected']} predicted={pred} reason={result['reason']}")
    print(f"  right={right} wrong={wrong} unsure={unsure} total={len(swaps)}")
    print("swap composites were held in memory and not written to disk")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
