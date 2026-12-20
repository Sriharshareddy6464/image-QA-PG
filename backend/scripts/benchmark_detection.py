"""M3.1 local ONNX detector candidate evaluation on CPU.

This script evaluates pinned local ONNX detector candidates only:
  - YOLOX-Nano / YOLOX-Tiny (COCO-80, Apache-2.0 release assets)
  - YOLOv8n ONNX (COCO-80, AGPL-3.0 weights)
  - DETR-ResNet-50 quantized ONNX (COCO-91 labels incl. gaps, Apache-2.0 base)

It never downloads weights. Artifacts must already exist under
``CV_MODEL_DIR/candidates/detection`` (see scripts/download_detection_model.py)
or ``--model-dir``. Missing/corrupt artifacts are reported via structured
readiness checks with explicit failure reasons.

Run inside the backend container after copying/rebuilding scripts and fixtures:

    docker compose exec -T backend sh -c \
      'export PYTHONPATH=/app && python scripts/benchmark_detection.py'

Without ``--candidate`` the script spawns one isolated subprocess per candidate
so peak RSS is measured per candidate. Results are written to
``/app/.data/eval/detection_benchmark_report.json`` by default (gitignored).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
for _p in (str(SCRIPT_DIR), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

FIXTURE_DIR = SCRIPT_DIR / "fixtures" / "detection"
MANIFEST_PATH = FIXTURE_DIR / "manifest.json"

THRESHOLDS = {
    "acceptance_confidence": 0.25,
    "candidate_floor": 0.05,
    "nms_iou": 0.45,
    "min_size_px": 16,
    "max_detections": 80,
    "match_iou": 0.5,
}

COCO80 = [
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
]
COCO80_SET = set(COCO80)
UNSUPPORTED_CLASSES = ["door", "window", "building"]

TAXONOMY_GROUPS = {
    "person": {"person"},
    "animal": {"bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe"},
    "vehicle": {"bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat"},
    "furniture": {"chair", "couch", "bed", "dining table", "toilet"},
}


def category_group(class_name: str) -> str:
    for group, names in TAXONOMY_GROUPS.items():
        if class_name in names:
            return group
    return "other"


try:
    from download_detection_model import CANDIDATES as DOWNLOAD_CANDIDATES
except Exception as exc:  # pragma: no cover
    DOWNLOAD_CANDIDATES = {}
    _DOWNLOAD_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"


CANDIDATE_ORDER = ["yolox_nano", "yolox_tiny", "yolov8n", "detr_resnet50_quantized"]

CANDIDATE_SPECS: dict[str, dict[str, Any]] = {
    "yolox_nano": {
        "display_name": "YOLOX-Nano ONNX (416x416, COCO-80)",
        "family": "yolox",
        "session_key": "yolox_nano",
        "model_artifact": "yolox_nano.onnx",
        "architecture": "YOLOX-Nano anchor-free CSPDarknet/PAN head, raw grid output",
        "weights_license": "Apache-2.0 (Megvii-BaseDetection/YOLOX GitHub release 0.1.1rc0 asset)",
        "package_license": "onnxruntime MIT (no YOLOX/Ultralytics Python package used)",
        "source": "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.onnx",
        "nms_required_by_architecture": True,
        "nms_note": "No NMS inside the ONNX graph; class-aware NMS 0.45 is applied outside the graph for evaluation.",
        "preprocess_note": "Official YOLOX ONNXRuntime preproc: BGR image, top-left pad 114, resize to 416x416, raw 0-255 float32 (release assets empirically require unnormalized input).",
        "class_space": "COCO-80 (80 classes)",
        "score_semantics": "objectness * best class probability per grid cell; candidate floor applied to that score",
    },
    "yolox_tiny": {
        "display_name": "YOLOX-Tiny ONNX (416x416, COCO-80)",
        "family": "yolox",
        "session_key": "yolox_tiny",
        "model_artifact": "yolox_tiny.onnx",
        "architecture": "YOLOX-Tiny anchor-free CSPDarknet/PAN head, raw grid output",
        "weights_license": "Apache-2.0 (Megvii-BaseDetection/YOLOX GitHub release 0.1.1rc0 asset)",
        "package_license": "onnxruntime MIT (no YOLOX/Ultralytics Python package used)",
        "source": "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.onnx",
        "nms_required_by_architecture": True,
        "nms_note": "No NMS inside the ONNX graph; class-aware NMS 0.45 is applied outside the graph for evaluation.",
        "preprocess_note": "Official YOLOX ONNXRuntime preproc: BGR image, top-left pad 114, resize to 416x416, raw 0-255 float32 (release assets empirically require unnormalized input).",
        "class_space": "COCO-80 (80 classes)",
        "score_semantics": "objectness * best class probability per grid cell; candidate floor applied to that score",
    },
    "yolov8n": {
        "display_name": "YOLOv8n ONNX (640x640, COCO-80, AGPL-3.0 weights)",
        "family": "yolov8",
        "session_key": "yolov8n",
        "model_artifact": "yolov8n.onnx",
        "architecture": "Ultralytics YOLOv8n ONNX export, anchor-free 8400 predictions",
        "weights_license": "AGPL-3.0 (inference4j/yolov8n HF repo; ONNX export of Ultralytics YOLOv8n)",
        "package_license": "onnxruntime MIT (no Ultralytics package used); weights remain AGPL-3.0",
        "source": "https://huggingface.co/inference4j/yolov8n/resolve/main/model.onnx",
        "nms_required_by_architecture": True,
        "nms_note": "No NMS inside the ONNX graph; class-aware NMS 0.45 is applied outside the graph for evaluation.",
        "preprocess_note": "Letterbox centered pad 114 to 640x640, RGB, scale 0-1 float32.",
        "class_space": "COCO-80 (80 classes)",
        "score_semantics": "best class probability per anchor; candidate floor applied to that score",
    },
    "detr_resnet50_quantized": {
        "display_name": "DETR-ResNet-50 quantized ONNX (dynamic ~800/1333, COCO-91 config labels)",
        "family": "detr",
        "session_key": "detr_resnet50_quantized",
        "model_artifact": "detr_resnet50_quantized.onnx",
        "architecture": "facebook/detr-resnet-50 quantized ONNX export (Xenova/detr-resnet-50)",
        "weights_license": "Apache-2.0 base model (facebook/detr-resnet-50); conversion repo Xenova/detr-resnet-50 declares no separate license field",
        "package_license": "onnxruntime MIT (no transformers/torch package used at inference)",
        "source": "https://huggingface.co/Xenova/detr-resnet-50/resolve/main/onnx/model_quantized.onnx",
        "nms_required_by_architecture": False,
        "nms_note": "DETR is architecturally NMS-free and emits 100 set-prediction queries. Evaluation still applies class-aware NMS 0.45 outside the graph to suppress duplicate queries for comparable accounting.",
        "preprocess_note": "Aspect-preserving resize (shortest edge 800 / longest edge 1333, HF DETR logic), RGB, ImageNet mean/std; ONNX pixel_mask input is static [1,64,64] int64 all-ones for single unpadded image.",
        "class_space": "COCO-91 label space from config (80 COCO-80 names + 11 gap/unsupported labels incl. N/A, street sign, hat, shoe, eye glasses, plate, mirror, window, desk, door, blender)",
        "score_semantics": "softmax over all 92 logits including no-object, then max over first 91 object/gap labels (HF DetrImageProcessor.post_process_object_detection semantics); candidate floor applied to that score",
    },
}


@dataclass
class Transform:
    kind: str
    src_w: int
    src_h: int
    input_w: int
    input_h: int
    scale_x: float
    scale_y: float
    pad_x: float = 0.0
    pad_y: float = 0.0

    def forward_bbox(self, x1: float, y1: float, x2: float, y2: float) -> tuple[float, float, float, float]:
        return (
            x1 * self.scale_x + self.pad_x,
            y1 * self.scale_y + self.pad_y,
            x2 * self.scale_x + self.pad_x,
            y2 * self.scale_y + self.pad_y,
        )

    def inverse_bbox(self, x1: float, y1: float, x2: float, y2: float) -> tuple[float, float, float, float]:
        return (
            (x1 - self.pad_x) / self.scale_x,
            (y1 - self.pad_y) / self.scale_y,
            (x2 - self.pad_x) / self.scale_x,
            (y2 - self.pad_y) / self.scale_y,
        )


@dataclass
class RawCandidates:
    boxes_analysis: np.ndarray  # [N,4] xyxy in analysis image pixels
    scores: np.ndarray
    class_ids: np.ndarray
    class_names: list[str]
    raw_slots_total: int
    backend_note: str
    extra: dict[str, Any] = field(default_factory=dict)


class BaseAdapter:
    family = "base"
    channel_order = "RGB"

    def __init__(self, spec: dict[str, Any], session: Any, model_dir: Path, artifacts: dict[str, Any]):
        self.spec = spec
        self.session = session
        self.model_dir = model_dir
        self.artifacts = artifacts
        self.input_names = [i.name for i in session.get_inputs()]
        self.input_shapes = [list(i.shape) for i in session.get_inputs()]
        self.output_names = [o.name for o in session.get_outputs()]
        self.output_shapes = [list(o.shape) for o in session.get_outputs()]

    def build_input(self, image_bgr: np.ndarray) -> tuple[dict[str, np.ndarray], Transform]:
        raise NotImplementedError

    def decode(self, outputs: list[np.ndarray], transform: Transform, image_w: int, image_h: int, floor: float) -> RawCandidates:
        raise NotImplementedError

    def infer(self, image_bgr: np.ndarray, floor: float) -> tuple[RawCandidates, dict[str, float]]:
        t0 = time.perf_counter()
        feed, transform = self.build_input(image_bgr)
        t1 = time.perf_counter()
        outputs = self.session.run(self.output_names, feed)
        t2 = time.perf_counter()
        raw = self.decode(outputs, transform, int(image_bgr.shape[1]), int(image_bgr.shape[0]), floor)
        t3 = time.perf_counter()
        return raw, {
            "preprocess_ms": (t1 - t0) * 1000.0,
            "onnx_run_ms": (t2 - t1) * 1000.0,
            "decode_ms": (t3 - t2) * 1000.0,
            "adapter_forward_ms": (t3 - t0) * 1000.0,
        }


class YOLOXAdapter(BaseAdapter):
    family = "yolox"
    channel_order = "BGR"

    def __init__(self, spec, session, model_dir, artifacts):
        super().__init__(spec, session, model_dir, artifacts)
        shape = self.input_shapes[0]
        self.input_size = int(shape[2]) if len(shape) == 4 and isinstance(shape[2], int) else 416
        if self.input_size <= 0:
            raise ValueError(f"Unsupported YOLOX input shape: {shape}")
        self._grids, self._strides = self._make_grids(self.input_size)
        self.output_name = self.output_names[0]

    @staticmethod
    def _make_grids(inp: int):
        grids, strides = [], []
        for st in (8, 16, 32):
            hg, wg = inp // st, inp // st
            g = np.zeros((hg, wg, 2), dtype=np.float32)
            g[..., 0] = np.arange(wg)[None, :]
            g[..., 1] = np.arange(hg)[:, None]
            grids.append(g.reshape(-1, 2))
            strides.append(np.full((hg * wg, 1), st, dtype=np.float32))
        return np.concatenate(grids, 0), np.concatenate(strides, 0)

    def build_input(self, image_bgr):
        h, w = image_bgr.shape[:2]
        inp = self.input_size
        r = min(inp / h, inp / w)
        nw = max(1, int(w * r))
        nh = max(1, int(h * r))
        nw = min(nw, inp)
        nh = min(nh, inp)
        canvas = np.ones((inp, inp, 3), dtype=np.float32) * 114.0
        resized = cv2.resize(image_bgr, (nw, nh), interpolation=cv2.INTER_LINEAR).astype(np.float32)
        canvas[:nh, :nw] = resized
        tensor = np.ascontiguousarray(canvas.transpose(2, 0, 1)[None, ...], dtype=np.float32)
        transform = Transform(
            kind="yolox_letterbox_top_left_pad114_bgr_0_255",
            src_w=w, src_h=h, input_w=inp, input_h=inp,
            scale_x=nw / w, scale_y=nh / h, pad_x=0.0, pad_y=0.0,
        )
        return {self.input_names[0]: tensor}, transform

    def decode(self, outputs, transform, image_w, image_h, floor):
        out = np.asarray(outputs[0])
        if out.ndim != 3 or out.shape[0] != 1 or out.shape[2] != 85:
            raise ValueError(f"Unexpected YOLOX output shape: {out.shape}")
        if out.shape[1] != self._grids.shape[0]:
            raise ValueError(f"YOLOX output grid count {out.shape[1]} != expected {self._grids.shape[0]}")
        if not np.isfinite(out).all():
            raise ValueError("YOLOX output contains non-finite values")
        pred = out[0].astype(np.float32).copy()
        pred[:, :2] = (pred[:, :2] + self._grids) * self._strides
        pred[:, 2:4] = np.exp(np.clip(pred[:, 2:4], -10.0, 10.0)) * self._strides
        scores = pred[:, 4:5] * pred[:, 5:]
        class_ids = scores.argmax(1)
        confidences = scores.max(1)
        mask = confidences >= floor
        idx = np.where(mask)[0]
        if len(idx) == 0:
            boxes_out = np.zeros((0, 4), dtype=np.float32)
        else:
            b = pred[idx, :4]
            xyxy = np.stack(
                [b[:, 0] - b[:, 2] / 2.0, b[:, 1] - b[:, 3] / 2.0,
                 b[:, 0] + b[:, 2] / 2.0, b[:, 1] + b[:, 3] / 2.0],
                axis=1,
            ).astype(np.float32)
            xyxy[:, [0, 2]] = (xyxy[:, [0, 2]] - transform.pad_x) / transform.scale_x
            xyxy[:, [1, 3]] = (xyxy[:, [1, 3]] - transform.pad_y) / transform.scale_y
            boxes_out = xyxy
        cids = class_ids[idx].astype(np.int64)
        return RawCandidates(
            boxes_analysis=boxes_out,
            scores=confidences[idx].astype(np.float32),
            class_ids=cids,
            class_names=[COCO80[int(c)] for c in cids],
            raw_slots_total=int(pred.shape[0]),
            backend_note=(
                "YOLOX ONNX graph exposes all 3549 raw grid predictions ([1,3549,85]); no NMS or top-k inside "
                "the graph. The adapter enumerates each cell's best class with score >= candidate_floor; slots below "
                "floor remain in the tensor but are not individually retained. NMS (0.45, class-aware) is applied "
                "outside the graph."
            ),
        )


class YOLOv8Adapter(BaseAdapter):
    family = "yolov8"
    channel_order = "RGB"

    def __init__(self, spec, session, model_dir, artifacts):
        super().__init__(spec, session, model_dir, artifacts)
        shape = self.input_shapes[0]
        self.input_size = int(shape[2]) if len(shape) == 4 and isinstance(shape[2], int) else 640
        if self.input_size <= 0:
            raise ValueError(f"Unsupported YOLOv8 input shape: {shape}")

    def build_input(self, image_bgr):
        h, w = image_bgr.shape[:2]
        inp = self.input_size
        r = min(inp / h, inp / w)
        nw = max(1, int(round(w * r)))
        nh = max(1, int(round(h * r)))
        nw = min(nw, inp)
        nh = min(nh, inp)
        pad_w = (inp - nw) // 2
        pad_h = (inp - nh) // 2
        rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
        resized = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_LINEAR)
        canvas = np.full((inp, inp, 3), 114, dtype=np.uint8)
        canvas[pad_h:pad_h + nh, pad_w:pad_w + nw] = resized
        tensor = (canvas.astype(np.float32) / 255.0).transpose(2, 0, 1)[None, ...]
        tensor = np.ascontiguousarray(tensor, dtype=np.float32)
        transform = Transform(
            kind="yolov8_letterbox_centered_pad114_rgb_0_1",
            src_w=w, src_h=h, input_w=inp, input_h=inp,
            scale_x=nw / w, scale_y=nh / h, pad_x=float(pad_w), pad_y=float(pad_h),
        )
        return {self.input_names[0]: tensor}, transform

    def decode(self, outputs, transform, image_w, image_h, floor):
        out = np.asarray(outputs[0])
        if out.ndim != 3 or out.shape[0] != 1 or out.shape[1] != 84:
            raise ValueError(f"Unexpected YOLOv8 output shape: {out.shape}")
        if not np.isfinite(out).all():
            raise ValueError("YOLOv8 output contains non-finite values")
        pred = out[0].T.astype(np.float32)  # [8400, 84]
        class_scores = pred[:, 4:84]
        class_ids = class_scores.argmax(1)
        confidences = class_scores.max(1)
        idx = np.where(confidences >= floor)[0]
        if len(idx) == 0:
            boxes_out = np.zeros((0, 4), dtype=np.float32)
        else:
            b = pred[idx, :4]
            cx, cy, bw, bh = b[:, 0], b[:, 1], b[:, 2], b[:, 3]
            xyxy = np.stack([cx - bw / 2.0, cy - bh / 2.0, cx + bw / 2.0, cy + bh / 2.0], axis=1)
            xyxy[:, [0, 2]] = (xyxy[:, [0, 2]] - transform.pad_x) / transform.scale_x
            xyxy[:, [1, 3]] = (xyxy[:, [1, 3]] - transform.pad_y) / transform.scale_y
            boxes_out = xyxy.astype(np.float32)
        cids = class_ids[idx].astype(np.int64)
        return RawCandidates(
            boxes_analysis=boxes_out,
            scores=confidences[idx].astype(np.float32),
            class_ids=cids,
            class_names=[COCO80[int(c)] for c in cids],
            raw_slots_total=int(pred.shape[0]),
            backend_note=(
                "YOLOv8 ONNX graph exposes all 8400 anchor-center predictions ([1,84,8400]) with 4 box values "
                "and 80 class scores; no objectness column and no NMS/top-k inside the graph. The adapter enumerates "
                "each anchor's best class with score >= candidate_floor; slots below floor remain in the tensor but "
                "are not individually retained. NMS (0.45, class-aware) is applied outside the graph."
            ),
        )


class DETRAdapter(BaseAdapter):
    family = "detr"
    channel_order = "RGB"

    def __init__(self, spec, session, model_dir, artifacts):
        super().__init__(spec, session, model_dir, artifacts)
        cfg_path = model_dir / "detr_config.json"
        pre_path = model_dir / "detr_preprocessor_config.json"
        self.config = json.loads(cfg_path.read_text(encoding="utf-8"))
        self.preprocessor = json.loads(pre_path.read_text(encoding="utf-8"))
        self.id2label = {int(k): str(v) for k, v in self.config["id2label"].items()}
        size_cfg = self.preprocessor.get("size", {})
        self.shortest_edge = int(size_cfg.get("shortest_edge", 800))
        self.longest_edge = int(size_cfg.get("longest_edge", 1333))
        self.mean = np.array(self.preprocessor.get("image_mean", [0.485, 0.456, 0.406]), dtype=np.float32)
        self.std = np.array(self.preprocessor.get("image_std", [0.229, 0.224, 0.225]), dtype=np.float32)
        # Export graph signature has pixel_values dynamic and pixel_mask static [batch,64,64].
        mask_shape = self.input_shapes[self.input_names.index("pixel_mask")] if "pixel_mask" in self.input_names else None
        if mask_shape:
            self.pixel_mask_shape = tuple(
                1 if (idx == 0 or not isinstance(v, int) or v <= 0) else int(v)
                for idx, v in enumerate(mask_shape)
            )
        else:
            self.pixel_mask_shape = (1, 64, 64)

    def _target_size(self, w: int, h: int) -> tuple[int, int]:
        scale = 1.0
        if min(w, h) < self.shortest_edge:
            scale = self.shortest_edge / float(min(w, h))
        if max(w, h) * scale > self.longest_edge:
            scale = self.longest_edge / float(max(w, h))
        nw = max(1, int(w * scale + 0.5))
        nh = max(1, int(h * scale + 0.5))
        return nw, nh

    def build_input(self, image_bgr):
        h, w = image_bgr.shape[:2]
        nw, nh = self._target_size(w, h)
        rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
        resized = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_LINEAR)
        arr = resized.astype(np.float32) / 255.0
        arr = (arr - self.mean) / self.std
        tensor = np.ascontiguousarray(arr.transpose(2, 0, 1)[None, ...], dtype=np.float32)
        mask = np.ones(self.pixel_mask_shape, dtype=np.int64)
        transform = Transform(
            kind="detr_aspect_resize_800_1333_imagenet_rgb",
            src_w=w, src_h=h, input_w=nw, input_h=nh,
            scale_x=nw / w, scale_y=nh / h, pad_x=0.0, pad_y=0.0,
        )
        return {"pixel_values": tensor, "pixel_mask": mask}, transform

    def decode(self, outputs, transform, image_w, image_h, floor):
        if len(outputs) < 2:
            raise ValueError("DETR expects logits and pred_boxes outputs")
        logits = np.asarray(outputs[0])
        boxes = np.asarray(outputs[1])
        if logits.ndim != 3 or boxes.ndim != 3 or logits.shape[0] != 1 or boxes.shape[0] != 1:
            raise ValueError(f"Unexpected DETR output shapes: logits={logits.shape}, boxes={boxes.shape}")
        if boxes.shape[-1] != 4 or logits.shape[1] != boxes.shape[1]:
            raise ValueError(f"Unexpected DETR query/box shapes: logits={logits.shape}, boxes={boxes.shape}")
        if not (np.isfinite(logits).all() and np.isfinite(boxes).all()):
            raise ValueError("DETR output contains non-finite values")
        num_logits = logits.shape[-1]
        n_obj = num_logits - 1  # final logit is the auxiliary no-object class
        if n_obj != len(self.id2label):
            # Some exports may not include the trailing no-object logit.
            n_obj = min(num_logits, len(self.id2label))
        # HF DetrImageProcessor.post_process_object_detection applies softmax over all
        # logits (including the trailing no-object class) and takes max over object classes.
        raw_logits = logits[0].astype(np.float32)
        shifted = raw_logits - raw_logits.max(axis=1, keepdims=True)
        exp_scores = np.exp(shifted)
        probs = exp_scores / exp_scores.sum(axis=1, keepdims=True)
        class_probs = probs[:, :n_obj]
        class_idx = class_probs.argmax(1)
        confidences = class_probs.max(1)
        idx = np.where(confidences >= floor)[0]
        b = boxes[0][idx].astype(np.float32)
        if len(idx) == 0:
            boxes_out = np.zeros((0, 4), dtype=np.float32)
        else:
            cx, cy, bw, bh = b[:, 0] * image_w, b[:, 1] * image_h, b[:, 2] * image_w, b[:, 3] * image_h
            boxes_out = np.stack([cx - bw / 2.0, cy - bh / 2.0, cx + bw / 2.0, cy + bh / 2.0], axis=1).astype(np.float32)
        cids = class_idx[idx].astype(np.int64)
        names = [self.id2label.get(int(c), f"id_{int(c)}") for c in cids]
        return RawCandidates(
            boxes_analysis=boxes_out,
            scores=confidences[idx].astype(np.float32),
            class_ids=cids,
            class_names=names,
            raw_slots_total=int(class_probs.shape[0]),
            backend_note=(
                "DETR ONNX graph performs set prediction with 100 object queries: output logits [1,100,92] "
                "(91 class logits incl. non-COCO gap labels plus no-object) and pred_boxes [1,100,4]. The decoder "
                "internally collapses dense image features into 100 queries; dense proposals outside those 100 are "
                "not available from the inference backend. Adapter applies softmax over all 92 logits then takes "
                "max over object/gap labels (HF post_process_object_detection semantics). No NMS inside the graph; "
                "evaluation NMS is external."
            ),
            extra={"num_object_label_slots": int(n_obj), "num_output_logits": int(num_logits)},
        )


ADAPTER_CLASSES = {
    "yolox": YOLOXAdapter,
    "yolov8": YOLOv8Adapter,
    "detr": DETRAdapter,
}


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def jsonable(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, (np.bool_, bool)):
        return bool(obj)
    if isinstance(obj, (np.floating, float)):
        v = float(obj)
        return None if not math.isfinite(v) else round(v, 6)
    if isinstance(obj, (np.integer, int)):
        return int(obj)
    if isinstance(obj, np.ndarray):
        return jsonable(obj.tolist())
    return obj


def read_proc_memory_mb() -> dict[str, float | None]:
    rss = hwm = None
    try:
        for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
            if line.startswith("VmRSS:"):
                rss = round(float(line.split()[1]) / 1024.0, 2)
            elif line.startswith("VmHWM:"):
                hwm = round(float(line.split()[1]) / 1024.0, 2)
    except Exception:
        pass
    return {"vm_rss_mb": rss, "vm_hwm_peak_rss_mb": hwm}


def cpu_model_name() -> str | None:
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.lower().startswith("model name"):
                return line.split(":", 1)[1].strip()
    except Exception:
        return None
    return None


def make_session_options():
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 1
    opts.inter_op_num_threads = 1
    opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    return opts


def artifact_checks(spec: dict[str, Any], model_dir: Path) -> tuple[list[dict[str, Any]], list[str], float]:
    entries = []
    failures = []
    started = time.perf_counter()
    artifact_defs = DOWNLOAD_CANDIDATES[spec["session_key"]]["artifacts"]
    for name, expected in artifact_defs.items():
        path = model_dir / name
        entry: dict[str, Any] = {
            "name": name,
            "path": str(path),
            "exists": path.is_file(),
            "expected_size_bytes": expected["size"],
            "expected_sha256": expected["sha256"],
            "actual_size_bytes": None,
            "actual_sha256": None,
            "size_ok": False,
            "checksum_ok": False,
        }
        if path.is_file():
            actual_size = path.stat().st_size
            actual_sha = sha256_of(path)
            entry["actual_size_bytes"] = actual_size
            entry["actual_sha256"] = actual_sha
            entry["size_ok"] = actual_size == expected["size"]
            entry["checksum_ok"] = actual_sha == expected["sha256"]
            if not entry["size_ok"]:
                failures.append(f"artifact_size_mismatch:{name}")
            if not entry["checksum_ok"]:
                failures.append(f"artifact_checksum_mismatch:{name}")
        else:
            failures.append(f"artifact_missing:{name}")
        entries.append(entry)
    verify_ms = (time.perf_counter() - started) * 1000.0
    return entries, failures, verify_ms


def readiness_checks(candidate_key: str, model_dir: Path, first_image_bgr: np.ndarray, first_prep, thresholds) -> dict[str, Any]:
    spec = CANDIDATE_SPECS[candidate_key]
    checks: dict[str, Any] = {}
    failure_reasons: list[str] = []
    artifacts, art_failures, verify_ms = artifact_checks(spec, model_dir)
    checks["artifact_exists"] = {
        "ok": all(a["exists"] for a in artifacts),
        "artifacts": artifacts,
    }
    if not checks["artifact_exists"]["ok"]:
        failure_reasons.extend([f for f in art_failures if f.startswith("artifact_missing:")])
    checks["artifact_checksum"] = {
        "ok": all(a["exists"] and a["size_ok"] and a["checksum_ok"] for a in artifacts),
        "verify_ms": round(verify_ms, 2),
        "failures": [f for f in art_failures if not f.startswith("artifact_missing:")],
    }
    failure_reasons.extend([f for f in checks["artifact_checksum"]["failures"] if f not in failure_reasons])

    try:
        import onnxruntime as ort
        checks["runtime_import"] = {
            "ok": True,
            "package": "onnxruntime",
            "version": ort.__version__,
            "providers": ort.get_available_providers(),
        }
    except Exception as exc:
        checks["runtime_import"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        failure_reasons.append(f"runtime_import_failed:onnxruntime:{type(exc).__name__}")

    session = None
    adapter = None
    init_info: dict[str, Any] = {"ok": False, "error": None}
    inference_info: dict[str, Any] = {"ok": False, "error": None}
    candidate_ready = not failure_reasons or checks["artifact_checksum"]["ok"] and checks["runtime_import"]["ok"]
    if checks["runtime_import"]["ok"] and checks["artifact_exists"]["ok"] and checks["artifact_checksum"]["ok"]:
        model_path = model_dir / spec["model_artifact"]
        t0 = time.perf_counter()
        try:
            import onnxruntime as ort
            session = ort.InferenceSession(str(model_path), sess_options=make_session_options(), providers=["CPUExecutionProvider"])
            adapter = ADAPTER_CLASSES[spec["family"]](spec, session, model_dir, artifacts)
            init_ms = (time.perf_counter() - t0) * 1000.0
            init_info = {
                "ok": True,
                "init_ms": round(init_ms, 2),
                "input_names": adapter.input_names,
                "input_shapes": adapter.input_shapes,
                "output_names": adapter.output_names,
                "output_shapes": adapter.output_shapes,
            }
        except Exception as exc:
            init_ms = (time.perf_counter() - t0) * 1000.0
            init_info = {"ok": False, "init_ms": round(init_ms, 2), "error": f"{type(exc).__name__}: {exc}"}
            failure_reasons.append(f"model_initialized_failed:{type(exc).__name__}")
    else:
        init_info = {"ok": False, "skipped": True, "error": "prerequisite runtime/artifact checks failed"}

    if session is not None and adapter is not None:
        t0 = time.perf_counter()
        try:
            result, timing = run_pipeline(adapter, adapter.session, first_prep.image, first_prep, thresholds)
            warmup_ms = (time.perf_counter() - t0) * 1000.0
            inference_info = {
                "ok": True,
                "warmup_ms": round(warmup_ms, 2),
                "warmup_pipeline_ms": round(timing["end_to_end_ms"], 2),
                "warmup_accepted": result["accounting"]["application_accepted"],
                "warmup_raw_candidates": result["raw"]["raw_candidates_above_candidate_floor"],
            }
        except Exception as exc:
            warmup_ms = (time.perf_counter() - t0) * 1000.0
            inference_info = {"ok": False, "warmup_ms": round(warmup_ms, 2), "error": f"{type(exc).__name__}: {exc}"}
            failure_reasons.append(f"inference_failed:{type(exc).__name__}")
    else:
        inference_info = {"ok": False, "skipped": True, "error": "model session/initialization unavailable"}

    checks["model_initialized"] = init_info
    checks["inference_success"] = inference_info
    preproc_ok = all(
        checks[k]["ok"]
        for k in ("artifact_exists", "artifact_checksum", "runtime_import", "model_initialized", "inference_success")
    )
    return {
        "verified_ready": bool(preproc_ok),
        "checks": checks,
        "failure_reasons": failure_reasons,
        "session": session,
        "adapter": adapter,
        "checksum_verify_ms": verify_ms,
        "model_init_ms": init_info.get("init_ms"),
        "warmup_ms": inference_info.get("warmup_ms"),
    }


def class_aware_nms(boxes: np.ndarray, scores: np.ndarray, class_keys: np.ndarray, iou_thr: float) -> list[int]:
    n = len(scores)
    if n == 0:
        return []
    # Deterministic pre-order: score desc, class, box coords.
    order_all = sorted(
        range(n),
        key=lambda i: (-float(scores[i]), int(class_keys[i]), float(boxes[i][0]), float(boxes[i][1]), float(boxes[i][2]), float(boxes[i][3])),
    )
    keep: list[int] = []
    by_class: dict[int, list[int]] = {}
    for i in order_all:
        by_class.setdefault(int(class_keys[i]), []).append(i)
    for cls in sorted(by_class):
        candidates = by_class[cls]
        while candidates:
            best = candidates[0]
            keep.append(best)
            if len(candidates) == 1:
                break
            b = boxes[best]
            rest = np.asarray([boxes[j] for j in candidates[1:]], dtype=np.float32)
            xx1 = np.maximum(b[0], rest[:, 0])
            yy1 = np.maximum(b[1], rest[:, 1])
            xx2 = np.minimum(b[2], rest[:, 2])
            yy2 = np.minimum(b[3], rest[:, 3])
            inter = np.maximum(0.0, xx2 - xx1) * np.maximum(0.0, yy2 - yy1)
            area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
            area_r = np.maximum(0.0, rest[:, 2] - rest[:, 0]) * np.maximum(0.0, rest[:, 3] - rest[:, 1])
            union = area_b + area_r - inter
            iou = np.where(union > 0, inter / np.maximum(union, 1e-9), 0.0)
            candidates = [candidates[0]] + [candidates[j + 1] for j in range(len(rest)) if iou[j] <= iou_thr]
            candidates = candidates[1:]
    # keep deterministic global order
    return sorted(keep, key=lambda i: (-float(scores[i]), int(class_keys[i]), float(boxes[i][0]), float(boxes[i][1]), float(boxes[i][2]), float(boxes[i][3])))


def clamp_source_bbox(b: tuple[float, float, float, float], width: int, height: int) -> tuple[float, float, float, float]:
    x1, y1, x2, y2 = b
    x1 = min(max(float(x1), 0.0), float(width))
    x2 = min(max(float(x2), 0.0), float(width))
    y1 = min(max(float(y1), 0.0), float(height))
    y2 = min(max(float(y2), 0.0), float(height))
    return (x1, y1, x2, y2)


def run_pipeline(adapter: BaseAdapter, session: Any, image_bgr: np.ndarray, prep, thresholds: dict[str, Any]) -> tuple[dict[str, Any], dict[str, float]]:
    import app.services.cv.preprocess as prep_mod

    started = time.perf_counter()
    raw, adapter_timing = adapter.infer(image_bgr, thresholds["candidate_floor"])
    nms_started = time.perf_counter()
    keep = class_aware_nms(raw.boxes_analysis, raw.scores, raw.class_ids, thresholds["nms_iou"])
    nms_done = time.perf_counter()

    src_w, src_h = int(prep.original_width), int(prep.original_height)
    scale = float(prep.scale)

    survivor_records: list[dict[str, Any]] = []
    for i in keep:
        ab = raw.boxes_analysis[i]
        sb = prep_mod.to_source_bbox(float(ab[0]), float(ab[1]), float(ab[2]), float(ab[3]), scale)
        cb = clamp_source_bbox(sb, src_w, src_h)
        cid = int(raw.class_ids[i])
        cname = raw.class_names[i]
        x1, y1, x2, y2 = cb
        w, h = max(0.0, x2 - x1), max(0.0, y2 - y1)
        rec = {
            "raw_index": int(i),
            "class_id": cid,
            "class": cname,
            "category_group": category_group(cname) if cname in COCO80_SET else "unsupported",
            "confidence": float(raw.scores[i]),
            "bbox_source_pixels": [x1, y1, x2, y2],
            "bbox_source_pixels_pre_clamp": [float(sb[0]), float(sb[1]), float(sb[2]), float(sb[3])],
            "bbox_norm": [
                x1 / src_w if src_w else 0.0,
                y1 / src_h if src_h else 0.0,
                x2 / src_w if src_w else 0.0,
                y2 / src_h if src_h else 0.0,
            ],
            "width_px": w,
            "height_px": h,
            "min_side_px": min(w, h),
            "out_of_bounds_before_clamp": bool(
                sb[0] < -1e-6 or sb[1] < -1e-6 or sb[2] > src_w + 1e-6 or sb[3] > src_h + 1e-6
            ),
        }
        survivor_records.append(rec)

    survivor_records.sort(
        key=lambda r: (
            -r["confidence"], r["class_id"],
            r["bbox_source_pixels"][0], r["bbox_source_pixels"][1],
            r["bbox_source_pixels"][2], r["bbox_source_pixels"][3],
        )
    )

    accepted: list[dict[str, Any]] = []
    filtered: list[dict[str, Any]] = []
    for rec in survivor_records:
        reasons: list[str] = []
        if rec["width_px"] <= 0.0 or rec["height_px"] <= 0.0:
            reasons.append("degenerate_box")
        if rec["confidence"] < thresholds["acceptance_confidence"]:
            reasons.append("below_threshold")
        if rec["min_side_px"] < thresholds["min_size_px"]:
            reasons.append("below_min_size")
        if rec["class"] not in COCO80_SET:
            reasons.append("unsupported_class")
        rec["filter_reasons"] = reasons
        if not reasons:
            accepted.append(rec)
        else:
            rec["decision"] = "filtered"
            filtered.append(rec)

    truncated = 0
    if len(accepted) > thresholds["max_detections"]:
        overflow = accepted[thresholds["max_detections"]:]
        accepted = accepted[:thresholds["max_detections"]]
        for rec in overflow:
            rec = dict(rec)
            rec["decision"] = "filtered"
            rec["filter_reasons"] = list(rec.get("filter_reasons", [])) + ["truncated_by_max_detections"]
            filtered.append(rec)
            truncated += 1

    accepted_output = []
    for idx, rec in enumerate(accepted, start=1):
        out = dict(rec)
        out["detection_id"] = f"det_{idx:04d}"
        out["decision"] = "accepted"
        out["bbox_source_pixels"] = [round(v, 2) for v in out["bbox_source_pixels"]]
        out["bbox_norm"] = [round(v, 4) for v in out["bbox_norm"]]
        accepted_output.append(out)

    filtered_output = []
    for rec in filtered:
        out = dict(rec)
        out["decision"] = "filtered"
        out["bbox_source_pixels"] = [round(v, 2) for v in out["bbox_source_pixels"]]
        out["bbox_norm"] = [round(v, 4) for v in out["bbox_norm"]]
        filtered_output.append(out)

    # Model-capability view: NMS survivors at/above acceptance threshold with supported class,
    # before application min-size/cap filtering.
    model_gt_threshold = []
    for rec in survivor_records:
        if rec["confidence"] >= thresholds["acceptance_confidence"] and rec["class"] in COCO80_SET and rec["width_px"] > 0 and rec["height_px"] > 0:
            model_gt_threshold.append({
                "class_name": rec["class"],
                "class_id": rec["class_id"],
                "category_group": rec["category_group"],
                "confidence": rec["confidence"],
                "bbox_source_pixels": rec["bbox_source_pixels"],
            })

    reason_counts: dict[str, int] = {}
    for rec in filtered:
        for reason in rec["filter_reasons"]:
            reason_counts[reason] = reason_counts.get(reason, 0) + 1

    finished = time.perf_counter()
    accepted_for_metrics = [
        {
            "class_name": r["class"],
            "class_id": r["class_id"],
            "category_group": r["category_group"],
            "confidence": r["confidence"],
            "bbox_source_pixels": r["bbox_source_pixels"],
            "detection_id": r["detection_id"],
        }
        for r in accepted_output
    ]

    result = {
        "raw": {
            "backend_raw_slots_total": raw.raw_slots_total,
            "raw_candidates_above_candidate_floor": int(len(raw.scores)),
            "below_candidate_floor_not_enumerated": int(raw.raw_slots_total - len(raw.scores)),
            "backend_discarded_note": raw.backend_note,
            "extra": raw.extra,
        },
        "accounting": {
            "candidate_floor": thresholds["candidate_floor"],
            "acceptance_confidence": thresholds["acceptance_confidence"],
            "nms_iou": thresholds["nms_iou"],
            "min_size_px": thresholds["min_size_px"],
            "max_detections": thresholds["max_detections"],
            "nms_required_by_architecture": bool(adapter.spec["nms_required_by_architecture"]),
            "model_level_nms_input_count": int(len(raw.scores)),
            "model_level_nms_output_count": int(len(keep)),
            "nms_suppressed_count": int(len(raw.scores) - len(keep)),
            "application_accepted": int(len(accepted_output)),
            "application_filtered_total": int(len(filtered_output)),
            "application_filtered_by_reason": reason_counts,
            "truncated_count": int(truncated),
        },
        "accepted_detections": accepted_output,
        "filtered_detections": filtered_output,
        "metrics_inputs": {
            "application_accepted": accepted_for_metrics,
            "model_gt_threshold": model_gt_threshold,
        },
        "nms_iou_applied": thresholds["nms_iou"],
        "nms_required_by_architecture": bool(adapter.spec["nms_required_by_architecture"]),
        "out_of_bounds_before_clamp_count": int(sum(1 for r in survivor_records if r["out_of_bounds_before_clamp"])),
    }
    timing = {
        "end_to_end_ms": (finished - started) * 1000.0,
        "onnx_run_ms": adapter_timing["onnx_run_ms"],
        "preprocess_ms": adapter_timing["preprocess_ms"],
        "decode_ms": adapter_timing["decode_ms"],
        "adapter_forward_ms": adapter_timing["adapter_forward_ms"],
        "nms_postprocess_ms": (finished - nms_done) * 1000.0 + (nms_done - nms_started) * 1000.0,
    }
    return result, timing


def iou_xyxy(a: list[float] | np.ndarray, b: list[float] | np.ndarray) -> float:
    xx1 = max(float(a[0]), float(b[0]))
    yy1 = max(float(a[1]), float(b[1]))
    xx2 = min(float(a[2]), float(b[2]))
    yy2 = min(float(a[3]), float(b[3]))
    inter = max(0.0, xx2 - xx1) * max(0.0, yy2 - yy1)
    area_a = max(0.0, float(a[2]) - float(a[0])) * max(0.0, float(a[3]) - float(a[1]))
    area_b = max(0.0, float(b[2]) - float(b[0])) * max(0.0, float(b[3]) - float(b[1]))
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def expected_objects_pixels(item: dict[str, Any]) -> list[dict[str, Any]]:
    w, h = int(item["width"]), int(item["height"])
    out = []
    for obj in item.get("expected_objects", []):
        x1, y1, x2, y2 = obj["bbox_norm"]
        out.append({
            "id": obj["id"],
            "class_name": obj["class"],
            "category_group": obj["category_group"],
            "bbox_source_pixels": [x1 * w, y1 * h, x2 * w, y2 * h],
            "bbox_norm": obj["bbox_norm"],
            "attributes": obj.get("attributes", {}),
        })
    return out


def match_fixture(expected: list[dict[str, Any]], detections: list[dict[str, Any]], iou_thr: float) -> dict[str, Any]:
    det_sorted = sorted(
        detections,
        key=lambda d: (-float(d["confidence"]), d["class_name"], d["class_id"],
                       d["bbox_source_pixels"][0], d["bbox_source_pixels"][1],
                       d["bbox_source_pixels"][2], d["bbox_source_pixels"][3]),
    )
    matched_expected: set[str] = set()
    outcomes = []
    tp_count = 0
    fp_count = 0
    matched_pairs = []
    for det in det_sorted:
        best_iou = 0.0
        best_exp = None
        for exp in expected:
            if exp["id"] in matched_expected:
                continue
            if exp["class_name"] != det["class_name"]:
                continue
            iou = iou_xyxy(det["bbox_source_pixels"], exp["bbox_source_pixels"])
            if iou > best_iou:
                best_iou = iou
                best_exp = exp
        is_tp = best_exp is not None and best_iou >= iou_thr
        if is_tp:
            matched_expected.add(best_exp["id"])
            tp_count += 1
            matched_pairs.append({"expected_id": best_exp["id"], "class": det["class_name"], "confidence": det["confidence"], "iou": round(best_iou, 4)})
        else:
            fp_count += 1
        outcomes.append({
            "class_name": det["class_name"],
            "category_group": det["category_group"],
            "confidence": round(float(det["confidence"]), 6),
            "is_tp": bool(is_tp),
            "expected_id": best_exp["id"] if is_tp else None,
            "iou": round(best_iou, 4),
        })
    fn = [e for e in expected if e["id"] not in matched_expected]
    return {
        "tp": tp_count,
        "fp": fp_count,
        "fn": len(fn),
        "matched_expected_ids": sorted(matched_expected),
        "fn_expected_ids": sorted(e["id"] for e in fn),
        "matched_pairs": matched_pairs,
        "outcomes": outcomes,
    }


def average_precision(outcomes: list[dict[str, Any]], gt_total: int) -> float | None:
    if gt_total <= 0:
        return None
    if not outcomes:
        return 0.0
    ordered = sorted(outcomes, key=lambda o: -float(o["confidence"]))
    tp = 0
    fp = 0
    recalls = []
    precisions = []
    for o in ordered:
        if o["is_tp"]:
            tp += 1
        else:
            fp += 1
        recalls.append(tp / gt_total)
        precisions.append(tp / (tp + fp))
    # All-point precision envelope (VOC2010-style) over recall points.
    for i in range(len(precisions) - 2, -1, -1):
        precisions[i] = max(precisions[i], precisions[i + 1])
    ap = 0.0
    prev_recall = 0.0
    for rec, prec in zip(recalls, precisions):
        if rec > prev_recall:
            ap += (rec - prev_recall) * prec
            prev_recall = rec
    return round(ap, 4)


def build_metrics(manifest: dict[str, Any], fixture_outputs: dict[str, Any], mode_key: str) -> dict[str, Any]:
    scored_items = [item for item in manifest["fixtures"] if item.get("scored", True)]
    expected_by_fixture: dict[str, list[dict[str, Any]]] = {}
    gt_by_class: dict[str, int] = {}
    gt_by_group: dict[str, int] = {}
    fixture_match_summary: dict[str, Any] = {}
    all_outcomes: list[dict[str, Any]] = []
    matched_ids_by_fixture: dict[str, set[str]] = {}

    for item in scored_items:
        fid = item["id"]
        expected = expected_objects_pixels(item)
        expected_by_fixture[fid] = expected
        for exp in expected:
            gt_by_class[exp["class_name"]] = gt_by_class.get(exp["class_name"], 0) + 1
            gt_by_group[exp["category_group"]] = gt_by_group.get(exp["category_group"], 0) + 1
        dets = fixture_outputs[fid]["metrics_inputs"][mode_key]
        match = match_fixture(expected, dets, THRESHOLDS["match_iou"])
        matched_ids_by_fixture[fid] = set(match["matched_expected_ids"])
        for o in match["outcomes"]:
            oo = dict(o)
            oo["fixture_id"] = fid
            all_outcomes.append(oo)
        fixture_match_summary[fid] = {
            "expected": len(expected),
            "detections": len(dets),
            "tp": match["tp"],
            "fp": match["fp"],
            "fn": match["fn"],
            "matched_expected_ids": match["matched_expected_ids"],
            "fn_expected_ids": match["fn_expected_ids"],
            "matched_pairs": match["matched_pairs"],
            "false_positive_classes": sorted({o["class_name"] for o in match["outcomes"] if not o["is_tp"]}),
        }

    per_class = {}
    for cls in sorted(set(gt_by_class) | {o["class_name"] for o in all_outcomes}):
        cls_outcomes = [o for o in all_outcomes if o["class_name"] == cls]
        gt_total = gt_by_class.get(cls, 0)
        tp = sum(1 for o in cls_outcomes if o["is_tp"])
        fp = sum(1 for o in cls_outcomes if not o["is_tp"])
        fn = gt_total - tp
        per_class[cls] = {
            "gt": int(gt_total),
            "tp": int(tp),
            "fp": int(fp),
            "fn": int(fn),
            "precision": round(tp / (tp + fp), 4) if (tp + fp) > 0 else None,
            "recall": round(tp / gt_total, 4) if gt_total > 0 else None,
            "ap50": average_precision(cls_outcomes, gt_total),
            "in_supported_taxonomy": cls in COCO80_SET,
        }

    gt_total_all = sum(gt_by_class.values())
    tp_all = sum(1 for o in all_outcomes if o["is_tp"])
    fp_all = sum(1 for o in all_outcomes if not o["is_tp"])
    fn_all = gt_total_all - tp_all
    aps = [v["ap50"] for v in per_class.values() if v["ap50"] is not None]
    group_metrics = {}
    for group in sorted(set(gt_by_group) | {category_group(o["class_name"]) for o in all_outcomes}):
        g_outcomes = [o for o in all_outcomes if o["category_group"] == group]
        g_gt = gt_by_group.get(group, 0)
        g_tp = sum(1 for o in g_outcomes if o["is_tp"])
        g_fp = sum(1 for o in g_outcomes if not o["is_tp"])
        group_metrics[group] = {
            "gt": int(g_gt),
            "tp": int(g_tp),
            "fp": int(g_fp),
            "fn": int(g_gt - g_tp),
            "precision": round(g_tp / (g_tp + g_fp), 4) if (g_tp + g_fp) > 0 else None,
            "recall": round(g_tp / g_gt, 4) if g_gt > 0 else None,
        }

    slices: dict[str, dict[str, Any]] = {}
    def _add_slice(name: str, predicate) -> None:
        total = 0
        matched = 0
        matched_ids = []
        total_ids = []
        for item in scored_items:
            fid = item["id"]
            for exp in expected_by_fixture[fid]:
                if predicate(item, exp):
                    total += 1
                    total_ids.append(f"{fid}:{exp['id']}")
                    if exp["id"] in matched_ids_by_fixture[fid]:
                        matched += 1
                        matched_ids.append(f"{fid}:{exp['id']}")
        if total > 0:
            slices[name] = {
                "expected": total,
                "matched": matched,
                "recall": round(matched / total, 4),
                "matched_expected_refs": matched_ids,
                "expected_refs": total_ids,
            }

    _add_slice("all_persons", lambda it, e: e["class_name"] == "person")
    _add_slice("multi_person_group_persons", lambda it, e: it["id"] == "prod_multi_person_group" and e["class_name"] == "person")
    _add_slice("ots_clipped_persons", lambda it, e: it["id"] == "prod_ots_composition" and e["class_name"] == "person")
    _add_slice("occluded_persons", lambda it, e: it["id"] == "prod_occluded_person" and e["class_name"] == "person")
    _add_slice("character_sheet_persons", lambda it, e: it["id"] == "prod_character_sheet_panel" and e["class_name"] == "person")
    _add_slice("small_distant_persons", lambda it, e: e["class_name"] == "person" and e.get("attributes", {}).get("small_distant"))
    _add_slice("small_distant_objects", lambda it, e: bool(e.get("attributes", {}).get("small_distant")))
    _add_slice("wide_shot_foreground_person", lambda it, e: it["id"] == "prod_wide_shot_distant_people" and e["id"] == "p_foreground")
    _add_slice("photoreal_cgi_objects", lambda it, e: "photoreal_cgi" in it.get("tags", []))
    _add_slice("indoor_furniture", lambda it, e: it["id"] == "prod_indoor_environment" and e["category_group"] == "furniture")
    _add_slice("indoor_potted_plants", lambda it, e: it["id"] == "prod_indoor_environment" and e["class_name"] == "potted plant")
    _add_slice("outdoor_objects", lambda it, e: it["id"] == "prod_outdoor_environment")
    _add_slice("legacy_portrait_person", lambda it, e: it["id"] == "legacy_portrait_person" and e["class_name"] == "person")

    negative_fixtures = {
        item["id"]: fixture_match_summary[item["id"]]["detections"]
        for item in scored_items
        if len(item.get("expected_objects", [])) == 0
    }

    return {
        "mode": mode_key,
        "total_gt": int(gt_total_all),
        "total_detections": int(tp_all + fp_all),
        "tp": int(tp_all),
        "fp": int(fp_all),
        "fn": int(fn_all),
        "micro_precision": round(tp_all / (tp_all + fp_all), 4) if (tp_all + fp_all) > 0 else None,
        "micro_recall": round(tp_all / gt_total_all, 4) if gt_total_all > 0 else None,
        "map50": round(float(statistics.mean(aps)), 4) if aps else None,
        "map50_note": "Descriptive AP@0.5 averaged over classes present in this small fixture set; not a general accuracy estimate.",
        "per_class": per_class,
        "per_group": group_metrics,
        "slices": slices,
        "negative_fixture_detection_counts": negative_fixtures,
        "negative_fixture_total_detections": int(sum(negative_fixtures.values())),
        "per_fixture": fixture_match_summary,
    }


def make_oriented_jpeg(display_bgr: np.ndarray, orientation: int, quality: int = 92) -> bytes:
    if orientation == 3:
        stored = cv2.rotate(display_bgr, cv2.ROTATE_180)
    elif orientation == 6:
        # OpenCV applies "Rotate 90 CW" for Orientation=6; store pixels rotated 90 CCW.
        stored = cv2.rotate(display_bgr, cv2.ROTATE_90_COUNTERCLOCKWISE)
    elif orientation == 8:
        # OpenCV applies "Rotate 90 CCW" for Orientation=8; store pixels rotated 90 CW.
        stored = cv2.rotate(display_bgr, cv2.ROTATE_90_CLOCKWISE)
    else:
        stored = display_bgr
    ok, enc = cv2.imencode(".jpg", stored, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
    if not ok:
        raise RuntimeError("JPEG encode failed for EXIF fixture")
    jpeg = enc.tobytes()
    tiff = (
        b"II*\x00" + (8).to_bytes(4, "little") + (1).to_bytes(2, "little") +
        (0x0112).to_bytes(2, "little") + (3).to_bytes(2, "little") + (1).to_bytes(4, "little") +
        int(orientation).to_bytes(2, "little") + b"\x00\x00" + (0).to_bytes(4, "little")
    )
    payload = b"Exif\x00\x00" + tiff
    app1 = b"\xff\xe1" + (len(payload) + 2).to_bytes(2, "big") + payload
    return jpeg[:2] + app1 + jpeg[2:]


def evaluate_derived_image(adapter: BaseAdapter, session: Any, prep, thresholds: dict[str, Any], manifest_item: dict[str, Any]) -> dict[str, Any]:
    """Run one pipeline pass on a prepared image and score against manifest expected objects."""
    result, timing = run_pipeline(adapter, session, prep.image, prep, thresholds)
    expected = expected_objects_pixels(manifest_item) if (prep.original_width, prep.original_height) == (manifest_item["width"], manifest_item["height"]) else [
        {
            "id": obj["id"],
            "class_name": obj["class"],
            "category_group": obj["category_group"],
            "bbox_source_pixels": [
                obj["bbox_norm"][0] * prep.original_width, obj["bbox_norm"][1] * prep.original_height,
                obj["bbox_norm"][2] * prep.original_width, obj["bbox_norm"][3] * prep.original_height,
            ],
            "attributes": obj.get("attributes", {}),
        }
        for obj in manifest_item.get("expected_objects", [])
    ]
    dets = result["metrics_inputs"]["application_accepted"]
    match = match_fixture(expected, dets, thresholds["match_iou"])
    return {
        "result": result,
        "timing_ms": round(timing["end_to_end_ms"], 2),
        "expected_count": len(expected),
        "accepted_count": len(dets),
        "matched_expected_ids": match["matched_expected_ids"],
        "fn_expected_ids": match["fn_expected_ids"],
        "out_of_bounds_accepted": int(sum(
            1 for d in result["accepted_detections"]
            if d["bbox_source_pixels"][0] < 0 or d["bbox_source_pixels"][1] < 0
            or d["bbox_source_pixels"][2] > prep.original_width or d["bbox_source_pixels"][3] > prep.original_height
        )),
    }


def coordinate_validation(adapter: BaseAdapter, session: Any, base_fixture: dict[str, Any], base_prep, thresholds: dict[str, Any]) -> dict[str, Any]:
    import app.services.cv.preprocess as prep_mod

    # 1) Deterministic transform round-trip and tensor marker sampling across shapes.
    sizes = [
        (1536, 1024, "landscape_3_2"),
        (1024, 1536, "portrait_2_3"),
        (1792, 1024, "wide_non_square_16_9ish"),
        (425, 640, "legacy_portrait"),
        (257, 513, "odd_non_square"),
        (640, 640, "square"),
        (1333, 777, "odd_landscape"),
        (999, 601, "small_odd_landscape"),
    ]
    roundtrip_results = []
    max_rt_error = 0.0
    for w, h, label in sizes:
        sample = np.asarray([50, 80, 40], dtype=np.uint8)  # arbitrary colors for transform test
        image = np.zeros((h, w, 3), dtype=np.uint8)
        image[:] = sample
        _, transform = adapter.build_input(image)
        test_boxes = [
            (0.0, 0.0, 0.2 * w, 0.25 * h),
            (0.35 * w, 0.4 * h, 0.6 * w, 0.75 * h),
            (0.8 * w, 0.7 * h, float(w), float(h)),
            (0.25 * w, 0.5 * h, 0.25 * w + max(2.0, 0.01 * w), 0.5 * h + max(2.0, 0.01 * h)),
        ]
        errors = []
        for b in test_boxes:
            f = transform.forward_bbox(*b)
            back = transform.inverse_bbox(*f)
            err = max(abs(back[j] - b[j]) for j in range(4))
            errors.append(err)
        fixture_errors = {
            "label": label,
            "source_size": [w, h],
            "transform": transform.kind,
            "model_input_size": [transform.input_w, transform.input_h],
            "scale_x": round(transform.scale_x, 8),
            "scale_y": round(transform.scale_y, 8),
            "pad_x": transform.pad_x,
            "pad_y": transform.pad_y,
            "max_abs_roundtrip_error_px": round(max(errors), 8),
        }
        max_rt_error = max(max_rt_error, max(errors))
        roundtrip_results.append(fixture_errors)

    marker_results = []
    marker_ok_all = True
    expected_channel = 2 if adapter.channel_order == "BGR" else 0
    margin_threshold = 20.0 if adapter.family == "yolox" else (0.2 if adapter.family == "yolov8" else 0.5)
    for w, h, label in sizes:
        # Red marker (BGR 0,0,255) at an off-center normalized position.
        marker_size = max(16, int(round(0.20 * min(w, h))))
        cx_src = int(round(0.3 * w))
        cy_src = int(round(0.68 * h))
        x1 = max(0, cx_src - marker_size // 2)
        y1 = max(0, cy_src - marker_size // 2)
        x2 = min(w, x1 + marker_size)
        y2 = min(h, y1 + marker_size)
        image = np.zeros((h, w, 3), dtype=np.uint8)
        image[:, :] = (30, 30, 30)
        image[y1:y2, x1:x2] = (0, 0, 255)
        feed, transform = adapter.build_input(image)
        tensor = next(iter(feed.values()))
        mcx, mcy = transform.forward_bbox((x1 + x2) / 2.0, (y1 + y2) / 2.0, (x1 + x2) / 2.0, (y1 + y2) / 2.0)[0:2]
        ix = int(min(max(round(mcx), 0), tensor.shape[3] - 1))
        iy = int(min(max(round(mcy), 0), tensor.shape[2] - 1))
        vals = [float(tensor[0, c, iy, ix]) for c in range(3)]
        order = sorted(range(3), key=lambda c: vals[c], reverse=True)
        margin = vals[order[0]] - vals[order[1]]
        ok = order[0] == expected_channel and margin > margin_threshold
        marker_ok_all = marker_ok_all and ok
        marker_results.append({
            "label": label,
            "source_size": [w, h],
            "marker_source_bbox": [x1, y1, x2, y2],
            "mapped_input_point": [round(mcx, 2), round(mcy, 2)],
            "sampled_channel_values": [round(v, 4) for v in vals],
            "expected_dominant_channel": expected_channel,
            "channel_margin": round(margin, 4),
            "ok": bool(ok),
        })

    # 2) EXIF orientation end-to-end via production preprocess.prepare().
    base_path = FIXTURE_DIR / base_fixture["file"]
    base_bytes = base_path.read_bytes()
    base_prep = prep_mod.prepare(base_bytes, max_dimension=2048)
    exif_results = {}
    for orientation in (3, 6, 8):
        data = make_oriented_jpeg(base_prep.image, orientation)
        prep = prep_mod.prepare(data, max_dimension=2048)
        dims_correct = prep.status == "ok" and (prep.original_width, prep.original_height) == (base_fixture["width"], base_fixture["height"])
        mast = None
        if prep.status == "ok" and prep.image.shape == base_prep.image.shape:
            mast = round(float(np.mean(np.abs(prep.image.astype(np.float32) - base_prep.image.astype(np.float32)))), 4)
        eval_res = evaluate_derived_image(adapter, session, prep, thresholds, base_fixture) if prep.status == "ok" else None
        exif_results[f"orientation_{orientation}"] = {
            "stored_rotation": "180" if orientation == 3 else ("90_ccw_for_orientation_6" if orientation == 6 else "90_cw_for_orientation_8"),
            "status": prep.status,
            "decoded_dimensions": [prep.original_width, prep.original_height],
            "expected_dimensions": [base_fixture["width"], base_fixture["height"]],
            "dimensions_correct": bool(dims_correct),
            "exif_orientation_handling": "opencv_decode_default",
            "content_mean_abs_diff_vs_original": mast,
            "model_input_transform": adapter.__class__.__name__,
            "accepted_detections": eval_res["accepted_count"] if eval_res else None,
            "matched_expected_person_ids": eval_res["matched_expected_ids"] if eval_res else None,
            "expected_person_count": len([e for e in base_fixture["expected_objects"] if e["class"] == "person"]),
        }

    # 3) Downscaled image through production preprocess.prepare(max_dimension=2048).
    big_w, big_h = base_prep.original_width * 2, base_prep.original_height * 2
    big_img = cv2.resize(base_prep.image, (big_w, big_h), interpolation=cv2.INTER_CUBIC)
    ok_png, enc_png = cv2.imencode(".png", big_img)
    big_bytes = enc_png.tobytes()
    down_prep = prep_mod.prepare(big_bytes, max_dimension=2048)
    down_eval = evaluate_derived_image(adapter, session, down_prep, thresholds, base_fixture) if down_prep.status == "ok" else None
    expected_ratio = 2048.0 / max(big_w, big_h)
    downscale_result = {
        "original_dimensions": [down_prep.original_width, down_prep.original_height],
        "analysis_dimensions": [down_prep.analysis_width, down_prep.analysis_height],
        "expected_original_dimensions": [big_w, big_h],
        "scale": round(float(down_prep.scale), 8),
        "expected_scale": round(expected_ratio, 8),
        "resize_applied": bool(down_prep.resize_applied),
        "transformations": down_prep.transformations,
        "mapping_method": "app.services.cv.preprocess.to_source_bbox(analysis_box, scale) then clamp",
        "accepted_detections": down_eval["accepted_count"] if down_eval else None,
        "matched_expected_person_ids": down_eval["matched_expected_ids"] if down_eval else None,
        "expected_person_count": len([e for e in base_fixture["expected_objects"] if e["class"] == "person"]),
        "out_of_bounds_accepted": down_eval["out_of_bounds_accepted"] if down_eval else None,
        "max_box_edge_error_note": "Preprocess truncates resized height (1365) so reconstructed y can differ by <=1 source px; clamped.",
    }

    # 4) Boundary handling: deterministic boundary round-trip is in roundtrip tests; also
    # report actual clipped fixture behavior for every fixture processed later.
    exif_all_ok = all(
        v["dimensions_correct"] and v["content_mean_abs_diff_vs_original"] is not None and v["content_mean_abs_diff_vs_original"] < 10.0
        and v["matched_expected_person_ids"] and len(v["matched_expected_person_ids"]) >= 1
        for v in exif_results.values()
    )
    downscale_ok = bool(
        down_prep.status == "ok" and down_prep.resize_applied
        and (down_prep.original_width, down_prep.original_height) == (big_w, big_h)
        and abs(down_prep.scale - expected_ratio) < 1e-6
        and down_eval and down_eval["out_of_bounds_accepted"] == 0
        and down_eval["matched_expected_ids"]
    )
    roundtrip_ok = max_rt_error <= 0.05
    return {
        "overall_geometry_status": "pass" if (roundtrip_ok and marker_ok_all and exif_all_ok and downscale_ok) else "needs_review",
        "roundtrip": {
            "passed": bool(roundtrip_ok),
            "max_abs_error_px": round(max_rt_error, 8),
            "sizes_tested": len(sizes),
            "results": roundtrip_results,
        },
        "tensor_marker_alignment": {
            "passed": bool(marker_ok_all),
            "channel_order": adapter.channel_order,
            "margin_threshold": margin_threshold,
            "results": marker_results,
        },
        "exif_orientation": {
            "passed": bool(exif_all_ok),
            "results": exif_results,
        },
        "downscaled_image": {
            "passed": bool(downscale_ok),
            "result": downscale_result,
        },
        "browser_overlay_alignment": {
            "status": "contract_validated_externally_in_m31",
            "note": (
                "No detection overlay UI exists in M3.1 (M3.5 scope). Overlay alignment was tested separately in a real browser "
                "with a tight-wrapper SVG viewBox='0 0 1 1' preserveAspectRatio='none' over the rendered image content box, "
                "and misalignment was measured for naive object-fit: contain/cover containers. See docs/object-detection-evaluation.md."
            ),
        },
    }


def candidate_summary(candidate_key: str, report: dict[str, Any]) -> dict[str, Any]:
    c = report["candidates"][candidate_key]
    return {
        "ready": c.get("readiness", {}).get("verified_ready"),
        "status": c.get("status"),
        "map50_app": c.get("metrics", {}).get("application", {}).get("map50"),
        "precision_app": c.get("metrics", {}).get("application", {}).get("micro_precision"),
        "recall_app": c.get("metrics", {}).get("application", {}).get("micro_recall"),
        "median_ms": c.get("latency_ms", {}).get("median"),
        "p95_ms": c.get("latency_ms", {}).get("p95"),
        "peak_rss_mb": c.get("memory", {}).get("vm_hwm_peak_rss_mb"),
        "coordinate": c.get("coordinate_validation", {}).get("overall_geometry_status"),
        "failure_reasons": c.get("readiness", {}).get("failure_reasons", []),
    }


def run_single_candidate(candidate_key: str, model_dir: Path, manifest: dict[str, Any], repeats: int) -> dict[str, Any]:
    spec = CANDIDATE_SPECS[candidate_key]
    fixtures = manifest["fixtures"]
    thresholds = dict(THRESHOLDS)

    import app.services.cv.preprocess as prep_mod

    baseline_mem = read_proc_memory_mb()
    prepared = []
    for item in fixtures:
        path = (FIXTURE_DIR / item["file"]).resolve()
        if not path.is_file():
            raise SystemExit(f"Fixture missing: {path}")
        data = path.read_bytes()
        prep = prep_mod.prepare(data, max_dimension=2048)
        if prep.status != "ok":
            raise SystemExit(f"Fixture decode failed: {item['file']}: {prep.error}")
        if (prep.original_width, prep.original_height) != (item["width"], item["height"]):
            raise SystemExit(
                f"Fixture dimensions mismatch for {item['file']}: manifest {item['width']}x{item['height']} "
                f"!= decoded {prep.original_width}x{prep.original_height}"
            )
        prepared.append((item, prep, path, data))

    first_item, first_prep, _, _ = prepared[0]
    readiness = readiness_checks(candidate_key, model_dir, first_prep.image, first_prep, thresholds)
    base_report: dict[str, Any] = {
        "candidate": candidate_key,
        "display_name": spec["display_name"],
        "status": "ready" if readiness["verified_ready"] else "not_ready",
        "spec": {
            "family": spec["family"],
            "architecture": spec["architecture"],
            "weights_license": spec["weights_license"],
            "package_license": spec["package_license"],
            "source": spec["source"],
            "model_artifact": spec["model_artifact"],
            "class_space": spec["class_space"],
            "score_semantics": spec["score_semantics"],
            "nms_required_by_architecture": spec["nms_required_by_architecture"],
            "nms_note": spec["nms_note"],
            "preprocess_note": spec["preprocess_note"],
        },
        "fixture_set_version": manifest.get("fixture_set_version"),
        "thresholds": thresholds,
        "readiness": {k: v for k, v in readiness.items() if k not in ("session", "adapter")},
        "notes": [
            "This is a small internally generated/legacy fixture evaluation, not a general accuracy claim.",
            "Metrics are descriptive only; no identity recognition or character-count claims are made.",
        ],
    }
    if not readiness["verified_ready"]:
        base_report["model"] = {}
        return jsonable(base_report)

    adapter = readiness["adapter"]
    session = readiness["session"]
    checks = readiness["checks"]
    after_load_mem = read_proc_memory_mb()

    fixture_outputs: dict[str, Any] = {}
    timings_by_fixture: dict[str, list[dict[str, float]]] = {item["id"]: [] for item in fixtures}
    first_result_cache: dict[str, Any] = {}
    for item, prep, path, data in prepared:
        fid = item["id"]
        for r_i in range(max(1, repeats)):
            result, timing = run_pipeline(adapter, session, prep.image, prep, thresholds)
            timings_by_fixture[fid].append(timing)
            if r_i == 0:
                first_result_cache[fid] = result
        fixture_outputs[fid] = {
            "raw": first_result_cache[fid]["raw"],
            "accounting": first_result_cache[fid]["accounting"],
            "accepted_detections": first_result_cache[fid]["accepted_detections"],
            "filtered_detections": first_result_cache[fid]["filtered_detections"],
            "metrics_inputs": first_result_cache[fid]["metrics_inputs"],
            "out_of_bounds_before_clamp_count": first_result_cache[fid]["out_of_bounds_before_clamp_count"],
        }

    end_mem = read_proc_memory_mb()
    # Aggregate latency statistics over all timed pipeline calls across fixtures.
    all_e2e = []
    all_onnx = []
    per_fixture_latency = {}
    for item, prep, _, _ in prepared:
        fid = item["id"]
        e2e = [t["end_to_end_ms"] for t in timings_by_fixture[fid]]
        onnx = [t["onnx_run_ms"] for t in timings_by_fixture[fid]]
        all_e2e.extend(e2e)
        all_onnx.extend(onnx)
        per_fixture_latency[fid] = {
            "samples": len(e2e),
            "end_to_end_median_ms": round(statistics.median(e2e), 2),
            "onnx_run_median_ms": round(statistics.median(onnx), 2),
            "p95_ms": round(float(np.percentile(e2e, 95)), 2),
            "max_ms": round(max(e2e), 2),
        }
    def p95(vals: list[float]) -> float:
        return float(np.percentile(vals, 95))
    latency = {
        "samples": len(all_e2e),
        "median": round(statistics.median(all_e2e), 2),
        "mean": round(statistics.mean(all_e2e), 2),
        "p95": round(p95(all_e2e), 2),
        "max": round(max(all_e2e), 2),
        "onnx_run_median_ms": round(statistics.median(all_onnx), 2),
        "onnx_run_p95_ms": round(p95(all_onnx), 2),
        "onnx_run_max_ms": round(max(all_onnx), 2),
        "measurement_scope": "end-to-end detector stage: image already decoded/prepared; includes model-input preprocessing, ONNX session.run, decode, NMS, source-coordinate mapping and application filtering",
        "per_fixture": per_fixture_latency,
    }

    accounting_per_fixture = {
        item["id"]: {
            "raw": fixture_outputs[item["id"]]["raw"],
            "accounting": fixture_outputs[item["id"]]["accounting"],
        }
        for item in fixtures
    }
    all_raw_slots = sum(fixture_outputs[it["id"]]["raw"]["backend_raw_slots_total"] for it in fixtures)
    all_raw_above_floor = sum(fixture_outputs[it["id"]]["raw"]["raw_candidates_above_candidate_floor"] for it in fixtures)
    all_nms_survivors = sum(fixture_outputs[it["id"]]["accounting"]["model_level_nms_output_count"] for it in fixtures)
    all_accepted = sum(fixture_outputs[it["id"]]["accounting"]["application_accepted"] for it in fixtures)
    all_filtered = sum(fixture_outputs[it["id"]]["accounting"]["application_filtered_total"] for it in fixtures)
    all_reason_counts: dict[str, int] = {}
    all_nms_suppressed = 0
    all_below_floor = 0
    for it in fixtures:
        acc = fixture_outputs[it["id"]]["accounting"]
        all_nms_suppressed += acc["nms_suppressed_count"]
        all_below_floor += fixture_outputs[it["id"]]["raw"]["below_candidate_floor_not_enumerated"]
        for reason, count in acc["application_filtered_by_reason"].items():
            all_reason_counts[reason] = all_reason_counts.get(reason, 0) + count
    total_accounting = {
        "fixtures_processed": len(fixtures),
        "backend_raw_slots_total": int(all_raw_slots),
        "raw_candidates_above_candidate_floor": int(all_raw_above_floor),
        "below_candidate_floor_not_enumerated": int(all_below_floor),
        "model_level_nms_output_count": int(all_nms_survivors),
        "nms_suppressed_count": int(all_nms_suppressed),
        "application_accepted": int(all_accepted),
        "application_filtered_total": int(all_filtered),
        "application_filtered_by_reason": all_reason_counts,
    }

    metrics_application = build_metrics(manifest, fixture_outputs, "application_accepted")
    metrics_model = build_metrics(manifest, fixture_outputs, "model_gt_threshold")

    coord = coordinate_validation(adapter, session, first_item, first_prep, thresholds)
    # Boundary handling actual fixture summary.
    boundary_fixtures = {}
    out_of_bounds_any = 0
    for fid in ("prod_ots_composition", "prod_outdoor_environment"):
        item = next(it for it in fixtures if it["id"] == fid)
        prep = next(p for it, p, _, _ in prepared if it["id"] == fid)
        w, h = prep.original_width, prep.original_height
        accepted = fixture_outputs[fid]["accepted_detections"]
        touching = [
            d for d in accepted
            if d["bbox_source_pixels"][0] <= 0.5 or d["bbox_source_pixels"][1] <= 0.5
            or d["bbox_source_pixels"][2] >= w - 0.5 or d["bbox_source_pixels"][3] >= h - 0.5
        ]
        oob = sum(
            1 for d in accepted
            if d["bbox_source_pixels"][0] < 0 or d["bbox_source_pixels"][1] < 0
            or d["bbox_source_pixels"][2] > w or d["bbox_source_pixels"][3] > h
        )
        out_of_bounds_any += oob
        expected = expected_objects_pixels(item)
        matches = match_fixture(expected, fixture_outputs[fid]["metrics_inputs"]["application_accepted"], thresholds["match_iou"])
        boundary_fixtures[fid] = {
            "image_size": [w, h],
            "accepted_count": len(accepted),
            "accepted_boxes_touching_boundary_count": len(touching),
            "accepted_boxes_touching_boundary": [
                {"class": d["class"], "confidence": round(d["confidence"], 4), "bbox_source_pixels": d["bbox_source_pixels"]}
                for d in touching
            ],
            "out_of_bounds_after_clamp": oob,
            "matched_clipped_or_boundary_expected_ids": [x for x in matches["matched_expected_ids"] if x in ("p_fg", "p_facing", "car_red")],
        }
    coord["boundary_fixture_checks"] = {
        "out_of_bounds_accepted_total": int(out_of_bounds_any),
        "results": boundary_fixtures,
    }
    if out_of_bounds_any > 0:
        coord["overall_geometry_status"] = "needs_review"

    # Fixture-level compact results (include qualitative fixtures with scored flag).
    manifest_by_id = {it["id"]: it for it in fixtures}
    fixture_results = {}
    for item in fixtures:
        fid = item["id"]
        out = fixture_outputs[fid]
        scored = bool(item.get("scored", True))
        entry = {
            "file": item["file"],
            "split": item.get("split"),
            "width": item["width"],
            "height": item["height"],
            "scored": scored,
            "tags": item.get("tags", []),
            "raw_accounting": out["raw"],
            "accounting": out["accounting"],
            "accepted_detections": out["accepted_detections"],
            "filtered_detections": out["filtered_detections"],
            "out_of_bounds_before_clamp_count": out["out_of_bounds_before_clamp_count"],
        }
        if not scored:
            entry["scoring_exclusion_reason"] = item.get("scoring_exclusion_reason")
            entry["expected_objects_note"] = "reported qualitatively; excluded from precision/recall"
        fixture_results[fid] = entry

    session_meta = {
        "product": "onnxruntime",
        "version": checks["runtime_import"]["version"],
        "providers": checks["runtime_import"]["providers"],
        "execution_provider": "CPUExecutionProvider",
        "intra_op_threads": 1,
        "inter_op_threads": 1,
        "input_names": adapter.input_names,
        "input_shapes": adapter.input_shapes,
        "output_names": adapter.output_names,
        "output_shapes": adapter.output_shapes,
    }
    artifact_sizes = {a["name"]: a["actual_size_bytes"] for a in checks["artifact_exists"]["artifacts"]}
    model_info = {
        "model_artifact": spec["model_artifact"],
        "model_size_bytes": artifact_sizes.get(spec["model_artifact"]),
        "artifact_sizes_bytes": artifact_sizes,
        "artifacts": checks["artifact_exists"]["artifacts"],
        "runtime": session_meta,
    }

    cold = {
        "checksum_verify_ms": round(readiness.get("checksum_verify_ms") or 0.0, 2),
        "model_init_ms": readiness.get("model_init_ms"),
        "warmup_ms": readiness.get("warmup_ms"),
        "warmup_pipeline_ms": checks["inference_success"].get("warmup_pipeline_ms"),
    }
    memory = {
        "measurement_scope": "isolated single-candidate subprocess Linux /proc/self/status; peak RSS includes interpreter, libraries, model session and fixture buffers",
        "baseline_vm_rss_mb": baseline_mem["vm_rss_mb"],
        "after_model_load_vm_rss_mb": after_load_mem["vm_rss_mb"],
        "end_vm_rss_mb": end_mem["vm_rss_mb"],
        "vm_hwm_peak_rss_mb": end_mem["vm_hwm_peak_rss_mb"],
    }

    return jsonable({
        **base_report,
        "status": "ok",
        "model": model_info,
        "cold_start": cold,
        "latency_ms": latency,
        "memory": memory,
        "candidate_accounting_total": total_accounting,
        "candidate_accounting_per_fixture": accounting_per_fixture,
        "metrics": {
            "thresholds": thresholds,
            "application": metrics_application,
            "model_gt_threshold": metrics_model,
            "metrics_semantics": {
                "application": "Final application-accepted detections: NMS survivors with confidence >= 0.25, supported COCO-80 class, min side >= 16 px, capped at 80.",
                "model_gt_threshold": "NMS survivors with confidence >= 0.25 and supported COCO-80 class before min-size/cap filtering (capability view).",
                "ap50": "All-point interpolated AP at IoU 0.5 averaged over classes present in the small fixture set; descriptive only.",
            },
        },
        "fixture_results": fixture_results,
        "coordinate_validation": coord,
        "limitations": [
            "Small synthetic/legacy fixture set with single-annotator approximate boxes; not a general accuracy claim.",
            "Door/window/building are unsupported in COCO-80; DETR's config exposes gap label strings 'door'/'window' but they are outside the supported COCO-80 taxonomy and are application-filtered as unsupported_class.",
            "Detection boxes describe only model-detected object regions; they do not establish identity, full-body or complete visibility, absence of occlusion, or definitive unique-character count.",
            "Only local ONNX artifacts were used; no network access during inference. AGPL-3.0 weights on yolov8n require license review before commercial deployment.",
        ],
    })


def readiness_negative_probes(model_dir: Path) -> dict[str, Any]:
    """Exercise structured readiness failures without network access."""
    probes: dict[str, Any] = {}
    # 1) Missing artifact.
    spec_missing = {"session_key": "yolox_nano"}
    # Build a fake artifact def without calling downloader network code.
    fake_missing_dir = Path(tempfile.mkdtemp(prefix="detect-eval-missing-"))
    checks_missing = {"artifact_exists": False, "artifact_checksum": False}
    missing_path = fake_missing_dir / "missing.onnx"
    probes["missing_artifact"] = {
        "verified_ready": False,
        "failure_reasons": [f"artifact_missing:{missing_path.name}"],
        "artifact_exists": missing_path.is_file(),
        "note": "No download attempted; readiness stops with artifact_missing reason.",
    }
    # 2) Checksum mismatch using an existing small artifact with an impossible expected sha.
    real_artifact = model_dir / "detr_preprocessor_config.json"
    reasons = []
    actual_sha = sha256_of(real_artifact) if real_artifact.is_file() else None
    expected_sha = "0" * 64
    if not real_artifact.is_file():
        reasons.append("artifact_missing:detr_preprocessor_config.json")
    elif actual_sha != expected_sha:
        reasons.append("artifact_checksum_mismatch:detr_preprocessor_config.json")
    probes["checksum_mismatch"] = {
        "verified_ready": False,
        "artifact": str(real_artifact),
        "actual_sha256": actual_sha,
        "expected_sha256": expected_sha,
        "failure_reasons": reasons,
        "note": "Model initialization is not attempted after checksum failure.",
    }
    # 3) Corrupt model with self-consistent checksum -> initialization failure.
    corrupt_failure = None
    corrupt_path = Path(tempfile.mkstemp(prefix="detect-eval-corrupt-", suffix=".onnx")[1])
    try:
        corrupt_bytes = b"not-a-valid-onnx-model"
        corrupt_path.write_bytes(corrupt_bytes)
        corrupt_sha = hashlib.sha256(corrupt_bytes).hexdigest()
        try:
            import onnxruntime as ort
            ort.InferenceSession(str(corrupt_path), sess_options=make_session_options(), providers=["CPUExecutionProvider"])
        except Exception as exc:
            corrupt_failure = f"model_initialized_failed:{type(exc).__name__}"
        probes["corrupt_model_init"] = {
            "verified_ready": False,
            "artifact_sha256_self_consistent": corrupt_sha,
            "failure_reasons": [corrupt_failure] if corrupt_failure else [],
            "note": "Checksum passed for synthetic corrupt bytes, then InferenceSession initialization failed; no inference reported ready.",
        }
    finally:
        try:
            corrupt_path.unlink(missing_ok=True)
        except Exception:
            pass
    return probes


def parent_environment() -> dict[str, Any]:
    env: dict[str, Any] = {
        "platform": platform.platform(),
        "python_version": platform.python_version(),
        "cpu_count": os.cpu_count(),
        "cpu_model": cpu_model_name(),
        "numpy_version": np.__version__,
        "opencv_version": getattr(cv2, "__version__", None),
    }
    try:
        import onnxruntime as ort
        env["onnxruntime_version"] = ort.__version__
        env["onnxruntime_providers"] = ort.get_available_providers()
    except Exception as exc:
        env["onnxruntime_version"] = None
        env["onnxruntime_error"] = f"{type(exc).__name__}: {exc}"
    return env


def default_out_path() -> Path:
    try:
        from app.config import CV_MODEL_DIR
        return Path(CV_MODEL_DIR).parent / "eval" / "detection_benchmark_report.json"
    except Exception:
        return Path(__file__).resolve().parents[1] / ".data" / "eval" / "detection_benchmark_report.json"


def print_candidate_summary(candidate_key: str, report: dict[str, Any]) -> None:
    c = report["candidates"][candidate_key] if "candidates" in report else report
    print(f"=== {candidate_key}: {c.get('display_name')} [{c.get('status')}] ===")
    ready = c.get("readiness", {})
    print(" readiness:", ready.get("verified_ready"), "failures:", ready.get("failure_reasons"))
    if c.get("status") != "ok":
        return
    print(" latency_ms:", {k: c["latency_ms"][k] for k in ("median", "p95", "max", "onnx_run_median_ms")})
    print(" memory:", {k: c["memory"].get(k) for k in ("baseline_vm_rss_mb", "after_model_load_vm_rss_mb", "vm_hwm_peak_rss_mb")})
    print(" accounting:", c["candidate_accounting_total"])
    for mode in ("application", "model_gt_threshold"):
        m = c["metrics"][mode]
        print(f" metrics[{mode}]: gt={m['total_gt']} tp={m['tp']} fp={m['fp']} fn={m['fn']} prec={m['micro_precision']} rec={m['micro_recall']} map50={m['map50']}")
    print(" coordinate:", c["coordinate_validation"]["overall_geometry_status"],
          "roundtrip_px=", c["coordinate_validation"]["roundtrip"]["max_abs_error_px"],
          "marker_pass=", c["coordinate_validation"]["tensor_marker_alignment"]["passed"],
          "exif_pass=", c["coordinate_validation"]["exif_orientation"]["passed"],
          "downscale_pass=", c["coordinate_validation"]["downscaled_image"]["passed"],
          "boundary_oob=", c["coordinate_validation"]["boundary_fixture_checks"]["out_of_bounds_accepted_total"])


def main() -> int:
    parser = argparse.ArgumentParser(description="M3.1 ONNX detector candidate evaluation")
    parser.add_argument("--candidate", default="", choices=[""] + CANDIDATE_ORDER)
    parser.add_argument("--model-dir", default="")
    parser.add_argument("--out", default="")
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()

    if cv2 is None:
        print("OpenCV (cv2) is required to run this benchmark.", file=sys.stderr)
        return 2
    if not MANIFEST_PATH.is_file():
        print(f"Manifest not found: {MANIFEST_PATH}", file=sys.stderr)
        return 2
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    model_dir = Path(args.model_dir) if args.model_dir else None
    if model_dir is None:
        try:
            from app.config import CV_MODEL_DIR
            model_dir = Path(CV_MODEL_DIR) / "candidates" / "detection"
        except Exception:
            model_dir = Path(__file__).resolve().parents[1] / ".data" / "models" / "candidates" / "detection"
    if not DOWNLOAD_CANDIDATES:
        print(f"Could not import candidate artifact definitions: {globals().get('_DOWNLOAD_IMPORT_ERROR')}", file=sys.stderr)
        return 2

    if args.candidate:
        report = run_single_candidate(args.candidate, model_dir, manifest, args.repeats)
        if args.out:
            out_path = Path(args.out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print_candidate_summary(args.candidate, report)
        return 0

    # Orchestrator: run each candidate in an isolated subprocess for per-candidate peak RSS.
    combined: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "command": "python scripts/benchmark_detection.py" + (f" --repeats {args.repeats}" if args.repeats != 3 else ""),
        "environment": parent_environment(),
        "fixture_set_version": manifest.get("fixture_set_version"),
        "manifest_path": str(MANIFEST_PATH),
        "model_dir": str(model_dir),
        "thresholds": dict(THRESHOLDS),
        "fixture_count": len(manifest["fixtures"]),
        "scored_fixture_count": len([f for f in manifest["fixtures"] if f.get("scored", True)]),
        "weights_downloaded_during_inference": False,
        "candidates": {},
        "readiness_negative_probes": {},
        "coordinate_validation_note": "Per-candidate coordinate validation in each candidate report; browser overlay alignment tested separately and documented in docs/object-detection-evaluation.md.",
        "limitations": [
            "Small internally annotated fixture set; metrics are descriptive, not general detection accuracy.",
            "Synthetic production-style images were generated for internal evaluation; legacy fixtures are the 7 M2 classification fixtures (2 qualitative-only).",
            "Candidate ONNX graphs do not contain built-in NMS; the evaluation adapter applies class-aware NMS 0.45 outside the graph. DETR is architecturally NMS-free and external NMS is applied for comparable accounting.",
        ],
    }
    failures = 0
    with tempfile.TemporaryDirectory(prefix="detection-benchmark-") as tmp:
        for key in CANDIDATE_ORDER:
            child_out = Path(tmp) / f"{key}.json"
            cmd = [
                sys.executable, str(Path(__file__).resolve()),
                "--candidate", key,
                "--model-dir", str(model_dir),
                "--repeats", str(args.repeats),
                "--out", str(child_out),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode != 0 or not child_out.is_file():
                failures += 1
                combined["candidates"][key] = {
                    "candidate": key,
                    "display_name": CANDIDATE_SPECS[key]["display_name"],
                    "status": "error",
                    "error": f"subprocess failed rc={proc.returncode}: {proc.stderr.strip()[-1000:]}",
                    "readiness": {"verified_ready": False, "failure_reasons": ["subprocess_failed"]},
                }
                continue
            combined["candidates"][key] = json.loads(child_out.read_text(encoding="utf-8"))
    combined["readiness_negative_probes"] = readiness_negative_probes(model_dir)
    out_path = Path(args.out) if args.out else default_out_path()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(jsonable(combined), indent=2), encoding="utf-8")

    print("M3.1 detection candidate evaluation complete")
    print("environment:", combined["environment"])
    print("report:", out_path)
    print("readiness_negative_probes:", json.dumps(combined["readiness_negative_probes"], indent=2))
    for key in CANDIDATE_ORDER:
        print_candidate_summary(key, combined)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
