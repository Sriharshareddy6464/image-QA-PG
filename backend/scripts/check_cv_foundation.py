"""Foundation checks for the local CV engine (M1).

Runs without external services from inside the backend environment:

    python scripts/check_cv_foundation.py
    python scripts/check_cv_foundation.py --base-url http://127.0.0.1:8000

Direct checks cover preprocessing (valid, large, corrupt, empty), source
immutability, the unified engine, the runtime registry and device fallback.
With --base-url the extended /api/health payload is also verified.
"""

import argparse
import hashlib
import sys

import numpy as np

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None

from app.config import (
    CV_CLASSIFICATION_MIN_CONFIDENCE,
    CV_DETECTION_CONFIDENCE,
    CV_INFERENCE_IMAGE_SIZE,
    CV_PIPELINE_VERSION,
    CV_PROCESSING_TIMEOUT_SECONDS,
    MEDIAPIPE_ENABLED,
    OCR_ENABLED,
    SEGMENTATION_ENABLED,
    YOLO_ENABLED,
)
from app.services.cv import device as device_manager
from app.services.cv import engine as cv_engine
from app.services.cv import preprocess

ALLOWED_MODULE_STATUS = {
    "ready",
    "available",
    "loading",
    "unavailable",
    "failed",
    "disabled",
}
LEGACY_MODULES = {"opencv", "yolo", "segmentation", "classification", "ocr", "mediapipe", "depth"}
DETAIL_FIELDS = {
    "id",
    "name",
    "task",
    "framework",
    "model",
    "version",
    "status",
    "enabled",
    "availability",
    "device",
    "error",
    "note",
    "verified",
}


class Runner:
    def __init__(self) -> None:
        self.failures = 0
        self.skips = 0

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        print(f"{'PASS' if ok else 'FAIL'}  {name}{f' — {detail}' if detail else ''}")
        if not ok:
            self.failures += 1

    def skip(self, name: str, reason: str) -> None:
        print(f"SKIP  {name} — {reason}")
        self.skips += 1


def jpeg_with_orientation(width: int = 640, height: int = 480) -> bytes:
    """Encode a JPEG and inject an EXIF orientation=6 (rotate 90 CW) tag."""
    image = np.zeros((height, width, 3), np.uint8)
    ok, buffer = cv2.imencode(".jpg", image)
    if not ok:
        raise SystemExit("Could not encode the EXIF frame.")
    data = buffer.tobytes()
    exif = (
        b"Exif\x00\x00II\x2a\x00\x08\x00\x00\x00\x01\x00"
        b"\x12\x01\x03\x00\x01\x00\x00\x00\x06\x00\x00\x00"
        b"\x00\x00\x00\x00"
    )
    app1 = b"\xff\xe1" + (len(exif) + 2).to_bytes(2, "big") + exif
    return data[:2] + app1 + data[2:]


def frame_png(width: int = 640, height: int = 480) -> bytes:
    image = np.zeros((height, width, 3), np.uint8)
    image[:] = (36, 24, 48)
    cv2.rectangle(image, (width // 5, height // 5), (width - 40, height - 40), (70, 120, 190), -1)
    cv2.circle(image, (width // 2, height // 3), 52, (205, 185, 165), -1)
    cv2.putText(
        image, "FOUNDATION", (30, height - 30), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (245, 245, 245), 3
    )
    ok, buffer = cv2.imencode(".png", image)
    if not ok:
        raise SystemExit("Could not encode the synthetic frame.")
    return buffer.tobytes()


def direct_checks(runner: Runner) -> bytes:
    payload = frame_png()
    digest = hashlib.sha256(payload).hexdigest()

    prepared = preprocess.prepare(payload)
    runner.check(
        "preprocess decodes a valid image",
        prepared.status == "ok" and prepared.image is not None,
        prepared.error or f"{prepared.original_width}x{prepared.original_height}",
    )
    runner.check(
        "original dimensions are preserved",
        prepared.original_width == 640 and prepared.original_height == 480,
    )
    runner.check("no resize for a small image", prepared.scale == 1.0 and not prepared.resize_applied)

    exif = preprocess.prepare(jpeg_with_orientation())
    runner.check(
        "EXIF orientation is applied during decode",
        exif.status == "ok"
        and exif.original_width == 480
        and exif.original_height == 640,
        f"{exif.original_width}x{exif.original_height}",
    )
    runner.check(
        "preprocessing metadata is traceable",
        prepared.metadata()["original_pixel_space"] == "source_image_pixels"
        and "scale" in prepared.metadata(),
    )

    large = preprocess.prepare(frame_png(3000, 1500), max_dimension=1024)
    runner.check(
        "large images are downscaled to the configured limit",
        large.status == "ok"
        and max(large.analysis_width, large.analysis_height) == 1024
        and large.original_width == 3000
        and large.original_height == 1500,
        f"scale={large.scale:.4f}",
    )
    runner.check(
        "large-image transform is recorded",
        large.resize_applied and "downscaled_long_edge" in large.transformations,
    )
    back = preprocess.to_source_pixels(large.analysis_width / 2, large.analysis_height / 2, large.scale)
    runner.check(
        "analysis coordinates map back to source pixels",
        abs(back[0] - 1500) < 1.5 and abs(back[1] - 750) < 1.5,
        f"{back[0]:.1f},{back[1]:.1f}",
    )

    corrupt = preprocess.prepare(b"this is not an image")
    runner.check(
        "corrupt bytes fail cleanly",
        corrupt.status == "failed" and corrupt.error_code == "decode_failed",
        corrupt.error or "",
    )
    empty = preprocess.prepare(b"")
    runner.check(
        "empty payload fails cleanly",
        empty.status == "failed" and empty.error_code == "empty",
    )

    result = cv_engine.analyze_image(payload)
    engine_meta = result.get("engine") or {}
    modules = engine_meta.get("modules") or {}
    runner.check("engine analysis reaches ok", result.get("status") == "ok", str(result.get("error") or ""))
    runner.check(
        "engine reports pipeline version and selected device",
        engine_meta.get("pipeline_version") == CV_PIPELINE_VERSION
        and engine_meta.get("device") not in {None, ""},
        f"{engine_meta.get('pipeline_version')} · {engine_meta.get('device')}",
    )
    runner.check("OpenCV module ran", modules.get("opencv") == "ok", str(modules))
    runner.check(
        "quality and palette evidence present",
        bool(result.get("quality")) and bool((result.get("colors") or {}).get("dominant")),
    )
    runner.check(
        "preprocessing provenance is attached",
        (result.get("preprocessing") or {}).get("original", {}).get("width") == 640,
    )
    runner.check(
        "timeout budget is recorded",
        engine_meta.get("timeout_seconds") == CV_PROCESSING_TIMEOUT_SECONDS,
    )
    detections = result.get("detections") or {}
    runner.check(
        "detection status is honest",
        detections.get("status") in {"ok", "unavailable", "disabled", "skipped", "failed"},
        detections.get("status", ""),
    )
    if YOLO_ENABLED and detections.get("status") == "ok":
        runner.check("detection reports confidence threshold", "threshold" in detections)
    else:
        runner.skip("detection threshold", f"detection status={detections.get('status')}")

    runner.check(
        "input bytes are unchanged",
        hashlib.sha256(payload).hexdigest() == digest,
    )
    return payload


def registry_checks(runner: Runner) -> None:
    status = cv_engine.engine_status()
    legacy = status.get("modules") or {}
    details = status.get("module_details") or {}

    runner.check(
        "legacy health contract keeps every module key",
        set(legacy) == LEGACY_MODULES,
        str(sorted(legacy)),
    )
    runner.check(
        "legacy module values use the documented vocabulary",
        all(value in {"ready", "unavailable", "disabled", "failed"} for value in legacy.values()),
        str(legacy),
    )
    runner.check(
        "module details cover every module",
        set(details) == LEGACY_MODULES,
        str(sorted(details)),
    )
    runner.check(
        "OpenCV is functionally ready",
        details.get("opencv", {}).get("status") == "ready"
        and details["opencv"].get("verified") is True,
        str(details.get("opencv", {}).get("version")),
    )
    runner.check(
        "module entries expose the full registry schema",
        all(DETAIL_FIELDS <= set(entry) for entry in details.values()),
    )
    runner.check(
        "module statuses stay in the registry vocabulary",
        all(entry["status"] in ALLOWED_MODULE_STATUS for entry in details.values()),
        str({key: entry["status"] for key, entry in details.items()}),
    )
    expected_enabled = {
        "yolo": YOLO_ENABLED,
        "segmentation": SEGMENTATION_ENABLED,
        "ocr": OCR_ENABLED,
        "mediapipe": MEDIAPIPE_ENABLED,
    }
    runner.check(
        "disabled modules are marked disabled",
        all(
            details[key]["status"] == "disabled"
            for key, enabled in expected_enabled.items()
            if not enabled
        ),
    )
    runner.check(
        "unavailable modules explain why",
        all(
            entry["status"] != "unavailable" or bool(entry["error"] or entry["note"])
            for entry in details.values()
        ),
    )
    runner.check(
        "only verified modules report ready",
        all(
            (entry["status"] != "ready") or entry["verified"]
            for entry in details.values()
        ),
    )

    capabilities = status.get("capabilities") or {}
    runner.check(
        "capabilities declare validation, preprocessing and classification",
        capabilities.get("validation", {}).get("implemented") is True
        and capabilities.get("preprocessing", {}).get("implemented") is True
        and capabilities.get("classification", {}).get("implemented") is True
        and capabilities.get("classification", {}).get("asset_role", {}).get("implemented")
        is True,
    )
    runner.check(
        "unimplemented capabilities are explicit",
        capabilities.get("embeddings", {}).get("implemented") is False
        and capabilities.get("tracking", {}).get("implemented") is False,
    )
    runner.check(
        "processing configuration is exposed",
        status["preprocessing"]["max_dimension"] > 0
        and status["preprocessing"]["timeout_seconds"] == CV_PROCESSING_TIMEOUT_SECONDS
        and status["preprocessing"]["inference_image_size"] == CV_INFERENCE_IMAGE_SIZE
        and status["preprocessing"]["confidence"]["detection"] == CV_DETECTION_CONFIDENCE
        and status["preprocessing"]["confidence"]["classification_min"] == CV_CLASSIFICATION_MIN_CONFIDENCE,
    )


def device_checks(runner: Runner) -> None:
    info = device_manager.status()
    runner.check(
        "device status reports framework and CUDA facts",
        isinstance(info.get("cuda_available"), bool)
        and "selected" in info
        and "devices" in info,
        f"selected={info.get('selected')} cuda={info.get('cuda_available')}",
    )
    cpu = device_manager.status("cpu")
    runner.check("explicit CPU request is honoured", cpu["selected"] == "cpu" and not cpu["fallback"])

    cuda = device_manager.status("cuda")
    if info["cuda_available"]:
        runner.check("CUDA request selects a GPU", cuda["selected"] != "cpu")
    else:
        runner.check(
            "CUDA request falls back to CPU with a reason",
            cuda["selected"] == "cpu" and cuda["fallback"] and bool(cuda["reason"]),
            str(cuda["reason"]),
        )

    auto = device_manager.status("auto")
    runner.check(
        "auto selection is valid",
        auto["selected"] == "cpu" or auto["selected"].isdigit(),
        auto["selected"],
    )


def http_checks(runner: Runner, base_url: str) -> None:
    import httpx

    try:
        response = httpx.get(f"{base_url.rstrip('/')}/api/health", timeout=10.0, trust_env=False)
    except Exception as exc:
        runner.check("health endpoint reachable", False, f"{exc.__class__.__name__}")
        return
    body = response.json() if response.status_code == 200 else {}
    cv = body.get("computer_vision") or {}
    runner.check("health endpoint reachable", response.status_code == 200)
    runner.check(
        "health keeps the legacy modules map",
        isinstance(cv.get("modules"), dict)
        and cv["modules"].get("opencv") == "ready",
        str(cv.get("modules")),
    )
    runner.check(
        "health exposes module_details",
        set(cv.get("module_details") or {}) == LEGACY_MODULES,
    )
    runner.check(
        "health exposes device_detail and pipeline version",
        bool((cv.get("device_detail") or {}).get("selected"))
        and cv.get("pipeline_version") == CV_PIPELINE_VERSION,
        f"{cv.get('pipeline_version')} · {(cv.get('device_detail') or {}).get('selected')}",
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="", help="also verify /api/health")
    args = parser.parse_args()

    if cv2 is None:
        raise SystemExit("OpenCV is required for these checks.")

    runner = Runner()
    direct_checks(runner)
    registry_checks(runner)
    device_checks(runner)
    if args.base_url:
        http_checks(runner, args.base_url)

    print()
    print(f"{runner.skips} skip(s), {runner.failures} failure(s).")
    if runner.failures:
        return 1
    print("All foundation checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
