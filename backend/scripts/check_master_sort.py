"""Small generated-image checks for the production-shot master sorter."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.services.matching.master_sort import sort_production_shots  # noqa: E402


def drawn_scene(background: tuple[int, int, int], mark: tuple[int, int, int]) -> np.ndarray:
    image = np.full((320, 480, 3), background, dtype=np.uint8)
    cv2.rectangle(image, (25, 25), (455, 200), mark, -1)
    cv2.rectangle(image, (65, 220), (415, 295), (80, 50, 20), -1)
    cv2.circle(image, (240, 120), 35, (30, 30, 30), -1)
    return image


def main() -> int:
    green_room = drawn_scene((70, 150, 70), (180, 210, 230))
    blue_room = drawn_scene((170, 75, 35), (40, 180, 210))
    alien = drawn_scene((240, 15, 170), (10, 245, 30))

    result = sort_production_shots(
        [{"master_id": "green", "image": green_room}, {"master_id": "blue", "image": blue_room}],
        [{"image_id": "same-green", "image": green_room}],
        min_score=0.9,
        min_margin=0.0,
    )
    assert result["results"][0]["status"] == "matched"
    assert result["results"][0]["master_id"] == "green"
    print("PASS clear match")

    result = sort_production_shots(
        [{"master_id": "green", "image": green_room}, {"master_id": "blue", "image": blue_room}],
        [{"image_id": "alien", "image": alien}],
        min_score=0.99,
        min_margin=0.0,
    )
    assert result["results"][0]["status"] == "no_match"
    assert result["results"][0]["master_id"] is None
    print("PASS below-threshold no_match")

    result = sort_production_shots(
        [{"master_id": "green", "image": green_room}, {"master_id": "green-copy", "image": green_room}],
        [{"image_id": "tie", "image": green_room}],
        min_score=0.8,
        min_margin=0.01,
    )
    assert result["results"][0]["status"] == "unsure"
    print("PASS close runner-up gives unsure")

    result = sort_production_shots(
        [{"master_id": "only", "image": green_room}],
        [{"image_id": "only-match", "image": green_room}],
        min_score=0.9,
        min_margin=0.0,
    )
    assert result["results"][0]["status"] == "matched"
    assert result["results"][0]["runner_up"] is None
    print("PASS one-master input")

    with tempfile.TemporaryDirectory() as temp:
        broken = Path(temp) / "unreadable.png"
        broken.write_text("not an image", encoding="utf-8")
        result = sort_production_shots(
            [{"master_id": "green", "image": green_room}],
            [{"image_id": "broken", "image": broken}, {"image_id": "good", "image": green_room}],
            min_score=0.9,
        )
        assert result["results"][0]["status"] == "error"
        assert result["results"][1]["status"] == "matched"
    print("PASS unreadable image is isolated")

    result = sort_production_shots(
        [{"master_id": "green", "image": green_room}],
        [{"image_id": "dupe-a", "image": green_room}, {"image_id": "dupe-b", "image": green_room}],
        min_score=0.9,
    )
    assert len(result["results"]) == 2
    assert result["results"][0]["duplicate_group"] == result["results"][1]["duplicate_group"]
    assert len(result["duplicates"]) == 1
    print("PASS duplicates are reported without dropping images")
    print("All master-sort checks passed (6 checks).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
