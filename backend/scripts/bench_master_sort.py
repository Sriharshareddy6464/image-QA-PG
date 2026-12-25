"""Real-image benchmark for the QRY-1 master-shot sorter (read-only inputs)."""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.services.matching.master_sort import sort_production_shots  # noqa: E402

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


def answer_for(path: Path) -> str:
    folder = path.parent.name.casefold()
    if folder == "visual inserts":
        return "no_match"
    if folder == "teacher_s images":
        return "teacher_side"
    return "student_side"


def group_for(path: Path, digest: str) -> str:
    stem = path.stem.casefold().replace("_", " ").replace("-", " ")
    stem = re.sub(r"\(\s*\d+\s*\)", " ", stem)
    stem = re.sub(r"\b(?:v\s*\d+|up|new|updated|final|copy)\b", " ", stem)
    stem = re.sub(r"(?<=\d)\.\d+(?=\s|$)", " ", stem)
    stem = re.sub(r"[^a-z0-9]+", " ", stem)
    stem = " ".join(stem.split())
    return f"hash:{digest}" if not stem else stem


def _decision(row: dict, threshold: float, margin_threshold: float) -> str:
    if row["score"] is None or row["score"] < threshold:
        return "no_match"
    if row["margin"] is not None and row["margin"] < margin_threshold:
        return "unsure"
    return row["raw_master"]


def _metrics(rows: list[dict], threshold: float, margin_threshold: float) -> dict:
    confusion = {truth: Counter() for truth in EXPECTED}
    right = unsure = no_match = wrong = 0
    failures = []
    for row in rows:
        prediction = _decision(row, threshold, margin_threshold)
        confusion[row["expected"]][prediction] += 1
        if prediction == "unsure":
            unsure += 1
        elif prediction == "no_match":
            no_match += 1
            if row["expected"] == "no_match":
                right += 1
            else:
                wrong += 1
                failures.append((row, prediction))
        elif prediction == row["expected"]:
            right += 1
        else:
            wrong += 1
            failures.append((row, prediction))
    recalls = [confusion[label][label] / sum(confusion[label].values())
               for label in EXPECTED if sum(confusion[label].values())]
    return {"total": len(rows), "right": right, "wrong": wrong, "unsure": unsure,
            "no_match": no_match, "accuracy": right / len(rows) if rows else 0.0,
            "balanced_accuracy": sum(recalls) / len(recalls) if recalls else 0.0,
            "confusion": confusion, "failures": failures}


def tune(rows: list[dict]) -> tuple[float, float]:
    """Select score and margin thresholds on tune groups only."""
    score_values = {0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9}
    score_values.update(round(float(row["score"]), 5) for row in rows if row["score"] is not None)
    margin_values = {0.0, 0.005, 0.01, 0.02, 0.025, 0.04, 0.06, 0.08, 0.1, 0.15}
    margin_values.update(round(float(row["margin"]), 5) for row in rows if row["margin"] is not None)
    candidates = []
    for threshold in sorted(score_values):
        for margin_threshold in sorted(margin_values):
            metrics = _metrics(rows, threshold, margin_threshold)
            candidates.append((metrics["balanced_accuracy"], metrics["accuracy"],
                               -metrics["unsure"], threshold, margin_threshold))
    best = max(candidates)
    return best[3], best[4]


def print_report(title: str, rows: list[dict], threshold: float, margin_threshold: float,
                 seconds_per_image: float, relative_root: Path) -> None:
    report = _metrics(rows, threshold, margin_threshold)
    print(f"\n{title}")
    print(f"thresholds: min_score={threshold:.5f}, min_margin={margin_threshold:.5f}")
    print(f"total={report['total']} right={report['right']} wrong={report['wrong']} "
          f"unsure={report['unsure']} no_match={report['no_match']} "
          f"accuracy={report['accuracy']:.4f} balanced_accuracy={report['balanced_accuracy']:.4f}")
    print("confusion (rows=answer, columns=prediction)")
    print("expected\\predicted | " + " | ".join(PREDICTED))
    for truth in EXPECTED:
        print(truth + " | " + " | ".join(str(report["confusion"][truth][pred]) for pred in PREDICTED))
    print(f"seconds_per_image_cpu={seconds_per_image:.5f}")
    print("wrong files:")
    if not report["failures"]:
        print("  none")
    for row, prediction in report["failures"]:
        print(f"  {row['path'].relative_to(relative_root)} | expected={row['expected']} "
              f"predicted={prediction} score={row['score']:.5f} margin="
              f"{row['margin'] if row['margin'] is not None else 'n/a'}")
    print("unsure files:")
    for row in rows:
        if _decision(row, threshold, margin_threshold) == "unsure":
            print(f"  {row['path'].relative_to(relative_root)} | expected={row['expected']} "
                  f"top={row['raw_master']} score={row['score']:.5f} margin={row['margin']:.5f}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", type=Path, default=DATA_ROOT)
    parser.add_argument("--min-score", type=float, default=None,
                        help="override tune-selected minimum similarity")
    parser.add_argument("--min-margin", type=float, default=None,
                        help="override tune-selected top-two margin")
    args = parser.parse_args()
    data_root = args.data_root
    masters_dir = data_root / "mastershots"
    production_root = data_root / "prodution shots"
    master_paths = sorted((p for p in masters_dir.iterdir() if p.suffix.lower() in IMAGE_EXTENSIONS),
                          key=lambda p: p.name.casefold())
    paths = sorted((p for p in production_root.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS),
                   key=lambda p: (p.parent.name.casefold(), p.name.casefold()))
    if not 1 <= len(master_paths) <= 10:
        raise SystemExit(f"expected 1 to 10 master images, found {len(master_paths)}")
    # Master IDs are opaque to the sorter. This mapping exists only in the
    # benchmark answer key, based on the explicitly named master files.
    master_map = {}
    for i, path in enumerate(master_paths, 1):
        name = path.name.casefold()
        label = "student_side" if "student" in name else "teacher_side" if "teacher" in name else f"master_{i:02d}"
        master_map[f"master_{i:02d}"] = label
    master_hashes = {file_hash(path) for path in master_paths}
    source_rows = []
    for i, path in enumerate(paths, 1):
        digest = file_hash(path)
        source_rows.append({"path": path, "hash": digest, "id": f"prod_{i:04d}",
                            "expected": answer_for(path), "group": group_for(path, digest)})
    master_copies = [row for row in source_rows if row["hash"] in master_hashes]
    scored_rows = [row for row in source_rows if row["hash"] not in master_hashes]

    start = time.perf_counter()
    raw = sort_production_shots(
        [{"master_id": f"master_{i:02d}", "image": path} for i, path in enumerate(master_paths, 1)],
        [{"image_id": row["id"], "image": row["path"]} for row in source_rows],
        min_score=-1.0,
        min_margin=0.0,
    )
    elapsed = time.perf_counter() - start
    by_id = {row["image_id"]: row for row in raw["results"]}
    samples = []
    errors = []
    for source in scored_rows:
        result = by_id[source["id"]]
        if result["status"] == "error":
            errors.append((source, result["error"]))
            continue
        top = result["master_id"]
        if top is None:
            # Thresholds were disabled above, so this should only mean a malformed score.
            top = max(result["runner_up"], key=lambda value: value["score"])["master_id"] if result["runner_up"] else None
        if top is None:
            errors.append((source, "no ranked master available"))
            continue
        samples.append({**source, "raw_master": master_map[top], "score": result["score"],
                        "margin": result["margin"]})

    group_names = sorted({row["group"] for row in samples})
    # Stable hash parity splits complete variant groups, never individual files.
    tune_groups = {group for group in group_names
                   if int(hashlib.sha256(group.encode("utf-8")).hexdigest()[-1], 16) % 2 == 0}
    if not tune_groups and group_names:
        tune_groups.add(group_names[0])
    if len(tune_groups) == len(group_names) and len(group_names) > 1:
        tune_groups.remove(group_names[-1])
    tune_rows = [row for row in samples if row["group"] in tune_groups]
    test_rows = [row for row in samples if row["group"] not in tune_groups]
    selected_score, selected_margin = tune(tune_rows) if tune_rows else (0.5, 0.025)
    threshold = args.min_score if args.min_score is not None else selected_score
    margin_threshold = args.min_margin if args.min_margin is not None else selected_margin
    seconds_per_image = elapsed / len(source_rows) if source_rows else 0.0

    print(f"masters={len(master_paths)} production_files={len(paths)} "
          f"exact_master_copies_excluded={len(master_copies)} "
          f"duplicate_groups_reported={len(raw['duplicates'])}")
    print(f"group_split: tune_groups={len(tune_groups)} heldout_groups={len(group_names)-len(tune_groups)} "
          f"tune_images={len(tune_rows)} heldout_images={len(test_rows)}")
    print(f"tune-selected thresholds: min_score={selected_score:.5f} min_margin={selected_margin:.5f}")
    print_report("TUNE HALF", tune_rows, threshold, margin_threshold, seconds_per_image, production_root)
    print_report("HELD-OUT HALF", test_rows, threshold, margin_threshold, seconds_per_image, production_root)
    print("excluded exact master copies:")
    for row in master_copies:
        print(f"  {row['path'].relative_to(production_root)}")
    print("unreadable production files:")
    if not errors:
        print("  none")
    for row, error in errors:
        print(f"  {row['path'].relative_to(production_root)} | {error}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
