"""Download pinned local ONNX detector artifacts (explicit provisioning only).

Usage (explicit provisioning step; never called by inference):

    python scripts/download_detection_model.py --selected
    python scripts/download_detection_model.py
    python scripts/download_detection_model.py --candidate yolox_nano
    python scripts/download_detection_model.py --dir /path/to/models --force

``--selected`` provisions the approved M3.2 primary detector (YOLOX-Nano ONNX)
into ``CV_MODEL_DIR/detection`` (``/app/.data/models/detection`` in the backend
container, persisted by the existing ``./backend/.data:/app/.data`` bind mount;
gitignored). Without ``--selected``, M3.1 evaluation candidates are stored under
``CV_MODEL_DIR/candidates/detection`` so the benchmark stays reproducible.

Each file is verified against a pinned byte size and SHA-256 before it is kept.
Inference must fail/report unavailable when an artifact is missing; it must not
fetch weights from the network.
"""

import argparse
import hashlib
import os
import sys
import urllib.request
from pathlib import Path

USER_AGENT = "imgqa-detection-candidate-downloader/1.0"

CANDIDATES = {
    "yolox_nano": {
        "license": "Apache-2.0 (Megvii-BaseDetection/YOLOX repository and release assets)",
        "source": "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.onnx",
        "artifacts": {
            "yolox_nano.onnx": {
                "url": "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.onnx",
                "sha256": "c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d",
                "size": 3659407,
            },
        },
    },
    "yolox_tiny": {
        "license": "Apache-2.0 (Megvii-BaseDetection/YOLOX repository and release assets)",
        "source": "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.onnx",
        "artifacts": {
            "yolox_tiny.onnx": {
                "url": "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.onnx",
                "sha256": "427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7",
                "size": 20219662,
            },
        },
    },
    "yolov8n": {
        "license": "AGPL-3.0 (inference4j/yolov8n ONNX export of Ultralytics YOLOv8n)",
        "source": "https://huggingface.co/inference4j/yolov8n/resolve/main/model.onnx",
        "artifacts": {
            "yolov8n.onnx": {
                "url": "https://huggingface.co/inference4j/yolov8n/resolve/main/model.onnx",
                "sha256": "65158dad735be799c2466fa15e260c09558080bd530b42a8d0c3d1b419afd8b5",
                "size": 12834838,
            },
        },
    },
    "detr_resnet50_quantized": {
        "license": "Apache-2.0 base model (facebook/detr-resnet-50); ONNX conversion repo Xenova/detr-resnet-50 declares no separate license field",
        "source": "https://huggingface.co/Xenova/detr-resnet-50",
        "artifacts": {
            "detr_resnet50_quantized.onnx": {
                "url": "https://huggingface.co/Xenova/detr-resnet-50/resolve/main/onnx/model_quantized.onnx",
                "sha256": "cae09a307ed9247da7e2ce8bcf81522a6817f1ea2e82b9c4dde59f5964b62b4f",
                "size": 43102531,
            },
            "detr_config.json": {
                "url": "https://huggingface.co/Xenova/detr-resnet-50/resolve/main/config.json",
                "sha256": "2daaf8af0b4fe9d075fd728a6967b89a1084849d1b25de26338f97cd6ef41466",
                "size": 4812,
            },
            "detr_preprocessor_config.json": {
                "url": "https://huggingface.co/Xenova/detr-resnet-50/resolve/main/preprocessor_config.json",
                "sha256": "fd7b4c38d03d99e37f75eebba889e064db89fed8fd451139442d010a11f2dc5e",
                "size": 455,
            },
        },
    },
}


SELECTED_MODEL = {
    "id": "yolox-nano-onnx-0.1.1rc0",
    "candidate": "yolox_nano",
    "version": "0.1.1rc0",
    "artifact": "yolox_nano.onnx",
}


def default_candidates_dir() -> Path:
    try:
        from app.config import CV_MODEL_DIR

        return Path(CV_MODEL_DIR) / "candidates" / "detection"
    except Exception:
        return Path(__file__).resolve().parents[1] / ".data" / "models" / "candidates" / "detection"


def default_selected_dir() -> Path:
    try:
        from app.config import CV_DETECTION_MODEL_DIR

        return Path(CV_DETECTION_MODEL_DIR)
    except Exception:
        return Path(__file__).resolve().parents[1] / ".data" / "models" / "detection"


def default_target_dir() -> Path:
    # Legacy helper name used by M3.1 callers: candidate evaluation directory.
    return default_candidates_dir()


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify(path: Path, expected: dict) -> tuple[bool, str]:
    if not path.is_file():
        return False, "missing"
    size = path.stat().st_size
    if size != expected["size"]:
        return False, f"size mismatch ({size} != {expected['size']})"
    actual = sha256_of(path)
    if actual != expected["sha256"]:
        return False, f"sha256 mismatch ({actual[:12]}...)"
    return True, "verified"


def download(name: str, expected: dict, target: Path) -> None:
    url = expected["url"]
    partial = target.with_name(target.name + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    print(f"Downloading {name} ({expected['size'] / 1e6:.2f} MB) from {url}")
    with urllib.request.urlopen(request, timeout=180) as response, partial.open("wb") as sink:
        total = 0
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            sink.write(chunk)
            total += len(chunk)
    ok, reason = verify(partial, expected)
    if not ok:
        partial.unlink(missing_ok=True)
        raise SystemExit(f"{name} failed verification: {reason}")
    partial.replace(target)
    print(f"  saved {target} ({total / 1e6:.2f} MB)")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--selected",
        action="store_true",
        help=(
            "provision the approved primary detector (yolox_nano.onnx) into "
            "CV_DETECTION_MODEL_DIR (default CV_MODEL_DIR/detection)"
        ),
    )
    parser.add_argument(
        "--dir",
        default="",
        help=(
            "target directory (defaults to CV_MODEL_DIR/detection with --selected, "
            "otherwise CV_MODEL_DIR/candidates/detection)"
        ),
    )
    parser.add_argument("--candidate", default="", choices=[""] + list(CANDIDATES), help="download only one candidate")
    parser.add_argument("--force", action="store_true", help="re-download even when verified")
    args = parser.parse_args()

    if args.selected:
        if args.candidate and args.candidate != SELECTED_MODEL["candidate"]:
            parser.error("--selected provisions yolox_nano and cannot be combined with another --candidate")
        target_dir = Path(args.dir) if args.dir else default_selected_dir()
        candidates = [SELECTED_MODEL["candidate"]]
        artifacts = CANDIDATES[SELECTED_MODEL["candidate"]]["artifacts"]
        label = f"selected detector {SELECTED_MODEL['id']}"
    else:
        target_dir = Path(args.dir) if args.dir else default_target_dir()
        candidates = [args.candidate] if args.candidate else list(CANDIDATES)
        artifacts = None
        label = "detection candidate"

    target_dir.mkdir(parents=True, exist_ok=True)
    failures = 0
    for candidate in candidates:
        candidate_artifacts = artifacts if artifacts is not None else CANDIDATES[candidate]["artifacts"]
        for name, expected in candidate_artifacts.items():
            target = target_dir / name
            ok, reason = verify(target, expected)
            if ok and not args.force:
                print(f"OK    {name} ({candidate}) — already {reason}")
                continue
            try:
                download(name, expected, target)
            except SystemExit as exc:
                print(f"FAIL  {name} — {exc}")
                failures += 1
            except Exception as exc:
                print(f"FAIL  {name} — {exc.__class__.__name__}: {exc}")
                failures += 1

    if failures:
        print(f"\n{failures} artifact(s) failed verification/download.")
        return 1
    print(f"\n{label} artifact(s) ready in {target_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
