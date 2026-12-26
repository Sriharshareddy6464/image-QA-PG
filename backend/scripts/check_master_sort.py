"""Small generated-image checks for the production-shot master sorter."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.services.matching.master_sort import (  # noqa: E402
    DEFAULT_MIN_MARGIN,
    DEFAULT_MIN_SCORE,
    sort_production_shots,
)
from app.services.matching import master_sort  # noqa: E402


def drawn_scene(background: tuple[int, int, int], mark: tuple[int, int, int]) -> np.ndarray:
    image = np.full((320, 480, 3), background, dtype=np.uint8)
    cv2.rectangle(image, (25, 25), (455, 200), mark, -1)
    cv2.rectangle(image, (65, 220), (415, 295), (80, 50, 20), -1)
    cv2.circle(image, (240, 120), 35, (30, 30, 30), -1)
    return image


def main() -> int:
    # Keep this algorithm test independent of the optional installed ONNX runtime.
    master_sort.detector.detect = lambda _image: {"status": "ok", "detections": []}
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

    student_bg = np.full((320, 480, 3), (70, 140, 190), np.uint8)
    teacher_bg = np.full((320, 480, 3), (45, 95, 55), np.uint8)
    student_bg[30:290, 160:320] = (5, 5, 220)
    teacher_bg[30:290, 160:320] = (220, 20, 5)
    student_with_teacher_person = np.full((320, 480, 3), (70, 140, 190), np.uint8)
    student_with_teacher_person[30:290, 160:320] = (220, 20, 5)
    detections = {"status": "ok", "detections": [{
        "class": "person", "bbox_source_pixels": [160, 30, 320, 290]
    }]}
    with patch("app.services.matching.master_sort.detector.detect", return_value=detections):
        result = sort_production_shots(
            [{"master_id": "student", "image": student_bg},
             {"master_id": "teacher", "image": teacher_bg}],
            [{"image_id": "swapped-person", "image": student_with_teacher_person}],
            min_score=0.9,
            min_margin=0.01,
        )
    assert result["results"][0]["master_id"] == "student"
    assert result["results"][0]["status"] == "matched"
    print("PASS masked person color cannot override matching background")

    broad_detection = {"status": "ok", "detections": [{
        "class": "person", "bbox_source_pixels": [0, 0, 480, 290]
    }]}
    with patch("app.services.matching.master_sort.detector.detect", return_value=broad_detection):
        result = sort_production_shots(
            [{"master_id": "only", "image": student_bg}],
            [{"image_id": "covered", "image": student_with_teacher_person}],
            min_score=0.0,
            min_margin=0.0,
        )
    assert result["results"][0]["status"] == "unsure"
    assert result["results"][0]["reason"] == "too_little_background"
    print("PASS insufficient visible background gives reasoned unsure")

    assert DEFAULT_MIN_SCORE == 0.88
    assert DEFAULT_MIN_MARGIN == 0.015
    print("PASS service and benchmark share default thresholds")
    print("All master-sort checks passed (9 checks).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
