"""Compare batched and per-shot sorting on ten read-only dataset images."""

import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.services.matching import master_sort  # noqa: E402

DATA_ROOT = Path(r"C:\Users\Sriharsha\Clients\fastpace\img-qa\dataset\testing files")
EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}


def main() -> None:
    images = sorted(path for path in DATA_ROOT.rglob("*") if path.is_file() and path.suffix.lower() in EXTENSIONS)[:10]
    if len(images) != 10:
        raise SystemExit(f"Expected ten real dataset images under {DATA_ROOT}; found {len(images)}.")
    masters = [{"master_id": f"master-{index}", "image": path.read_bytes()} for index, path in enumerate(images[:2])]
    shots = [{"image_id": f"shot-{index}", "image": path.read_bytes()} for index, path in enumerate(images[2:])]
    no_people = {"status": "ok", "detections": []}
    with patch("app.services.matching.master_sort.detector.detect", return_value=no_people):
        batch = master_sort.sort_production_shots(masters, shots)
        prepared = master_sort.prepare_master_features(masters)
        incremental = [
            master_sort.sort_shot_with_master_features(prepared, shot["image"], shot["image_id"])
            for shot in shots
        ]
    answer_fields = ("master_id", "status", "reason", "score", "runner_up", "margin", "background_fraction")
    for path, expected, actual in zip(images[2:], batch["results"], incremental, strict=True):
        if any(expected.get(key) != actual.get(key) for key in answer_fields):
            raise SystemExit(f"Sorting mismatch for {path.name}: batch={expected}; incremental={actual}")
        print(f"PASS {path.name}: {actual['status']} / {actual['master_id']}")
    print("PASS ten real dataset images match batched and incremental sorting (detector stubbed; ONNX runtime unavailable).")


if __name__ == "__main__":
    main()
