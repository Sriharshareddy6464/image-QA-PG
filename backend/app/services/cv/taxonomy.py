"""Class taxonomy and identity boundary for local object detection (M3.2).

The selected detector is YOLOX-Nano with COCO-80 classes. Raw class names and
ids are preserved; groups are a stable, documented projection over them.
Door, window and building are explicitly unsupported because COCO-80 does not
contain them and no unrelated class may be mapped to them.
"""

COCO80: tuple[str, ...] = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck",
    "boat", "traffic light", "fire hydrant", "stop sign", "parking meter", "bench",
    "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra",
    "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove",
    "skateboard", "surfboard", "tennis racket", "bottle", "wine glass", "cup", "fork",
    "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange", "broccoli",
    "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch", "potted plant",
    "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote", "keyboard",
    "cell phone", "microwave", "oven", "toaster", "sink", "refrigerator", "book",
    "clock", "vase", "scissors", "teddy bear", "hair drier", "toothbrush",
)
COCO80_SET = set(COCO80)
COCO80_BY_ID = {index: name for index, name in enumerate(COCO80)}
UNSUPPORTED_CLASSES: tuple[str, ...] = ("door", "window", "building")

# Exact mapping evaluated in M3.1 (docs/object-detection-evaluation.md).
# Furniture includes toilet as a documented equivalent; every other supported
# COCO-80 class outside these groups stays group "other" with raw class kept.
TAXONOMY_GROUPS: dict[str, set[str]] = {
    "person": {"person"},
    "animal": {
        "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear",
        "zebra", "giraffe",
    },
    "vehicle": {
        "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
    },
    "furniture": {"chair", "couch", "bed", "dining table", "toilet"},
}
GROUP_ORDER: tuple[str, ...] = ("person", "animal", "vehicle", "furniture", "other")

BBOX_FORMAT: tuple[str, ...] = ("x_min", "y_min", "x_max", "y_max")
CANONICAL_COORDINATE_SPACE = "source_image_pixels"
LEGACY_COORDINATE_SPACE = "analysis_image_pixels"
STAGE_VERSION = "1.0"
IDENTITY_SCOPE = (
    "Visible object and person bounding boxes only; no character identity, "
    "face recognition, names or tracking."
)
STAGE_NOTE = "Object detection does not establish character identity."
LIMITATIONS = (
    "Small, distant, blurry or heavily occluded objects (including people) may be "
    "missed at the 416x416 detector input or by minimum-size filtering; missing "
    "detections are not proof of absence."
)
COORDINATE_NOTE = (
    "bbox_pixels is in resized analysis-image pixels for legacy consumers. "
    "bbox_source_pixels, centroid_source_pixels and canonical normalized coordinates "
    "are in the original image pixel space as decoded by OpenCV (EXIF orientation "
    "applied at decode; the original file is unchanged)."
)
ARTIFACT_PREPROCESSING_NOTE = (
    "BGR image, aspect-preserving resize with top-left pad 114 to 416x416, "
    "raw 0-255 float32; score = objectness * best class probability; "
    "class-aware NMS outside the ONNX graph."
)


def class_name_for_id(class_id: int) -> str:
    if class_id not in COCO80_BY_ID:
        raise ValueError(f"Unsupported detection class id: {class_id}")
    return COCO80_BY_ID[class_id]


def category_group(class_name: str) -> str:
    """Map a supported or unknown raw class name to an M3 taxonomy group."""
    for group, names in TAXONOMY_GROUPS.items():
        if class_name in names:
            return group
    return "other"


def class_coverage() -> dict[str, str]:
    coverage = {name: "supported" for name in COCO80}
    coverage.update({name: "unsupported" for name in UNSUPPORTED_CLASSES})
    return coverage
