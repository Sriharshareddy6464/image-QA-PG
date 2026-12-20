"""Benchmark candidate visual-content classifiers on the M2 fixtures.

Candidates:
  A. CLIP ViT-B/32 int8 ONNX zero-shot (the selected model) — full attribute set
  B. MobileNetV2-050 ImageNet-1k ONNX — object classes mapped via keywords
  C. OpenCV deterministic heuristics (fallback)

Usage (inside the backend environment with classifier deps installed):

    python scripts/benchmark_classification.py
    python scripts/benchmark_classification.py --out /tmp/benchmark.json

Candidate B artifacts are not required: if missing, the candidate is skipped.
"""

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import numpy as np

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None

from app.config import CV_CLASSIFICATION_MIN_CONFIDENCE, CV_MODEL_DIR
from app.services.cv import classifier

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "classification"
MOBILENET_DIR = Path(CV_MODEL_DIR) / "candidates" / "mobilenetv2_050"
MOBILENET_MODEL = MOBILENET_DIR / "mobilenetv2_050.onnx"
MOBILENET_LABELS = MOBILENET_DIR / "imagenet_labels.json"

# Permissive hand mapping from ImageNet-1k synonym names (first synonym) to
# the M2 attributes. Many required attributes have no ImageNet equivalent.
IMAGENET_ATTRIBUTES = {
    "person_present": {
        "groom",
        "bride",
        "bridegroom",
        "scuba diver",
        "ballplayer",
    },
    "indoor_scene": {
        "library",
        "shoe shop",
        "bookshop",
        "bakery",
        "butcher shop",
        "tobacco shop",
        "toyshop",
        "restaurant",
        "cinema",
        "confectionery",
        "grocery store",
        "barbershop",
        "kitchen",
    },
    "architecture": {
        "mosque",
        "dome",
        "palace",
        "castle",
        "church",
        "monastery",
        "bell cote",
        "triumphal arch",
        "suspension bridge",
        "viaduct",
        "lighthouse",
        "obelisk",
        "megalith",
        "stone wall",
        "cliff dwelling",
    },
    "landscape": {
        "valley",
        "alp",
        "cliff",
        "seashore",
        "lakeside",
        "promontory",
        "sandbar",
        "geyser",
        "volcano",
        "coral reef",
    },
    "document": {
        "web site",
        "menu",
        "envelope",
        "book jacket",
        "comic book",
        "crossword puzzle",
    },
}
# style (photograph vs illustration) and day/night are not represented in
# ImageNet-1k; no keyword set is defined for them.

_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def load_manifest() -> list[dict]:
    return json.loads((FIXTURE_DIR / "manifest.json").read_text(encoding="utf-8"))["images"]


def expected_pairs(manifest: list[dict]) -> int:
    return sum(len(item["expected_confident"]) for item in manifest)


def score_labels(manifest: list[dict], per_file: dict[str, set[str]]) -> dict:
    matched = 0
    forbidden = 0
    for item in manifest:
        labels = per_file.get(item["file"], set())
        matched += len(labels & set(item["expected_confident"].values()))
        forbidden += len(labels & set(item.get("forbidden_labels") or []))
    return {
        "expected_matches": matched,
        "expected_total": expected_pairs(manifest),
        "forbidden_hits": forbidden,
    }


def run_clip(manifest: list[dict]) -> dict:
    classifier.reset()
    cold_start = time.perf_counter()
    first_image = cv2.imread(str(FIXTURE_DIR / manifest[0]["file"]), cv2.IMREAD_COLOR)
    classifier.classify(first_image)
    cold_ms = int((time.perf_counter() - cold_start) * 1000)

    per_file = {}
    timings = []
    predictions = {}
    for item in manifest:
        image = cv2.imread(str(FIXTURE_DIR / item["file"]), cv2.IMREAD_COLOR)
        started = time.perf_counter()
        result = classifier.classify(image)
        timings.append((time.perf_counter() - started) * 1000)
        per_file[item["file"]] = set(result.get("confident_labels") or [])
        predictions[item["file"]] = {
            group: {
                "label": entry.get("label"),
                "confidence": entry.get("confidence"),
                "uncertain": entry.get("uncertain"),
            }
            for group, entry in (result.get("groups") or {}).items()
        }
    score = score_labels(manifest, per_file)
    size = sum(
        (Path(classifier.model_dir()) / name).stat().st_size
        for name in classifier.MODEL_FILES
        if (Path(classifier.model_dir()) / name).is_file()
    )
    return {
        "name": "A. CLIP ViT-B/32 int8 (zero-shot)",
        "direct_groups": len(classifier.GROUP_ORDER),
        "total_groups": len(classifier.GROUP_ORDER),
        "size_bytes": size,
        "cold_load_ms": cold_ms,
        "median_ms": round(statistics.median(timings), 1),
        "max_ms": round(max(timings), 1),
        **score,
        "predictions": predictions,
        "status": "ok",
    }


def prepare_mobilenet(path: Path) -> np.ndarray:
    rgb = cv2.cvtColor(cv2.imread(str(path), cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
    height, width = rgb.shape[:2]
    scale = 256 / min(height, width)
    resized_h, resized_w = int(round(height * scale)), int(round(width * scale))
    resized = cv2.resize(rgb, (resized_w, resized_h), interpolation=cv2.INTER_CUBIC)
    top, left = (resized_h - 224) // 2, (resized_w - 224) // 2
    crop = resized[top : top + 224, left : left + 224].astype(np.float32) / 255.0
    normalized = (crop - _MEAN) / _STD
    return normalized.transpose(2, 0, 1)[None, ...]


def run_mobilenet(manifest: list[dict]) -> dict | None:
    if not MOBILENET_MODEL.is_file() or not MOBILENET_LABELS.is_file():
        return None
    import onnxruntime as ort

    labels = json.loads(MOBILENET_LABELS.read_text(encoding="utf-8"))
    cold_start = time.perf_counter()
    session = ort.InferenceSession(str(MOBILENET_MODEL), providers=["CPUExecutionProvider"])
    input_name = session.get_inputs()[0].name
    first = prepare_mobilenet(FIXTURE_DIR / manifest[0]["file"])
    session.run(None, {input_name: first})
    cold_ms = int((time.perf_counter() - cold_start) * 1000)

    timings = []
    per_file = {}
    top5_by_file = {}
    predictions = {}
    for item in manifest:
        tensor = prepare_mobilenet(FIXTURE_DIR / item["file"])
        started = time.perf_counter()
        logits = session.run(None, {input_name: tensor})[0][0]
        timings.append((time.perf_counter() - started) * 1000)
        shifted = np.exp(logits - logits.max())
        probs = shifted / shifted.sum()
        order = np.argsort(probs)[::-1][:5]
        top5 = [
            {"label": labels[str(int(index))].split(",")[0].strip(), "confidence": round(float(probs[int(index)]), 3)}
            for index in order
        ]
        top5_by_file[item["file"]] = top5
        names = {row["label"].lower() for row in top5}
        mapped = {label for label, keywords in IMAGENET_ATTRIBUTES.items() if names & keywords}
        per_file[item["file"]] = mapped
        predictions[item["file"]] = {"top5": top5, "mapped_attributes": sorted(mapped)}
    score = score_labels(manifest, per_file)
    required = set().union(*(set(item["expected_confident"]) for item in manifest))
    mapped_groups = {group for group in required if group in IMAGENET_ATTRIBUTES}
    return {
        "name": "B. MobileNetV2-050 ImageNet-1k",
        "direct_groups": 0,
        "total_groups": len(classifier.GROUP_ORDER),
        "mappable_groups": sorted(mapped_groups),
        "size_bytes": MOBILENET_MODEL.stat().st_size,
        "cold_load_ms": cold_ms,
        "median_ms": round(statistics.median(timings), 1),
        "max_ms": round(max(timings), 1),
        **score,
        "predictions": predictions,
        "status": "ok",
    }


def run_heuristics(manifest: list[dict]) -> dict:
    per_file = {}
    timings = []
    predictions = {}
    for item in manifest:
        image = cv2.imread(str(FIXTURE_DIR / item["file"]), cv2.IMREAD_COLOR)
        started = time.perf_counter()
        result = classifier._heuristics_result(image)
        timings.append((time.perf_counter() - started) * 1000)
        per_file[item["file"]] = set(result.get("confident_labels") or [])
        predictions[item["file"]] = {
            group: {
                "label": entry.get("label"),
                "confidence": entry.get("confidence"),
                "uncertain": entry.get("uncertain"),
            }
            for group, entry in (result.get("groups") or {}).items()
        }
    score = score_labels(manifest, per_file)
    return {
        "name": "C. OpenCV deterministic heuristics (fallback)",
        "direct_groups": 0,
        "total_groups": len(classifier.GROUP_ORDER),
        "size_bytes": 0,
        "cold_load_ms": 0,
        "median_ms": round(statistics.median(timings), 2),
        "max_ms": round(max(timings), 2),
        **score,
        "predictions": predictions,
        "status": "partial",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="", help="write raw benchmark JSON to this path")
    args = parser.parse_args()

    if cv2 is None:
        raise SystemExit("OpenCV is required for the benchmark.")
    if not classifier.dependencies_available() or not classifier.model_files_present():
        raise SystemExit("Install requirements-classifier.txt and download the CLIP model first.")

    manifest = load_manifest()
    results = [run_clip(manifest)]
    mobilenet = run_mobilenet(manifest)
    if mobilenet is not None:
        results.append(mobilenet)
    else:
        print("SKIP  MobileNetV2 candidate artifacts not found in", MOBILENET_DIR)
    results.append(run_heuristics(manifest))

    print(f"Fixtures: {len(manifest)} · threshold: {CV_CLASSIFICATION_MIN_CONFIDENCE}")
    print()
    print(f"{'Candidate':44} {'Size MB':>8} {'Cold ms':>8} {'Med ms':>7} {'Groups':>7} {'Matched':>8} {'Forbidden':>10}")
    for row in results:
        print(
            f"{row['name']:44} {row['size_bytes'] / 1e6:8.1f} {row['cold_load_ms']:8d} "
            f"{row['median_ms']:7.1f} {row['direct_groups']}/{row['total_groups']:<5} "
            f"{row['expected_matches']:>4}/{row['expected_total']:<3} {row['forbidden_hits']:>10}"
        )
    print()
    for row in results:
        print(f"## {row['name']}")
        for file, prediction in row["predictions"].items():
            if "top5" in prediction:
                summary = ", ".join(f"{item['label']} {item['confidence']}" for item in prediction["top5"])
                print(f"  {file}: {summary} | mapped={prediction['mapped_attributes']}")
            else:
                summary = ", ".join(
                    f"{group}={entry.get('label')}({entry.get('confidence')}{'?' if entry.get('uncertain') else ''})"
                    for group, entry in prediction.items()
                    if entry.get("label") is not None
                )
                print(f"  {file}: {summary}")
        print()

    if args.out:
        Path(args.out).write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
