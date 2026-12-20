"""Download the local CLIP ViT-B/32 int8 classifier artifacts.

Usage (inside the backend environment or container):

    python scripts/download_classifier_model.py
    python scripts/download_classifier_model.py --dir /path/to/models/clip --force

Files come from the Xenova/clip-vit-base-patch32 ONNX export (MIT). Each file
is verified against a pinned SHA-256 before it is kept. Inference never uses
the network; this script is the only download step.
"""

import argparse
import hashlib
import os
import sys
import urllib.request
from pathlib import Path

BASE_URL = "https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/main"
USER_AGENT = "imgqa-classifier-model-downloader/1.0"

ARTIFACTS = {
    "vision_model_quantized.onnx": {
        "sha256": "583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299",
        "size": 89117001,
    },
    "text_model_quantized.onnx": {
        "sha256": "73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a",
        "size": 64504507,
    },
    "tokenizer.json": {
        "sha256": "f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd",
        "size": 2224119,
    },
    "config.json": {
        "sha256": "493ef57ff783e42d1530c91b53469b7fdf8db8a9c1408e86998fcb7899a4f495",
        "size": 4524,
    },
    "preprocessor_config.json": {
        "sha256": "6f638fb9401a6d6296feff533ee7efe657b787c49f954f82f5906b36ef2a1b1f",
        "size": 520,
    },
}


def default_target_dir() -> Path:
    env = os.getenv("CV_CLASSIFIER_DIR")
    if env:
        return Path(env)
    try:
        from app.config import CV_CLASSIFIER_DIR

        return Path(CV_CLASSIFIER_DIR)
    except Exception:
        return Path(__file__).resolve().parents[1] / ".data" / "models" / "clip"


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
    url = f"{BASE_URL}/{name}"
    partial = target.with_name(target.name + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    print(f"Downloading {name} ({expected['size'] / 1e6:.1f} MB) from {url}")
    with urllib.request.urlopen(request, timeout=120) as response, partial.open("wb") as sink:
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
    print(f"  saved {target} ({total / 1e6:.1f} MB)")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", default="", help="target directory (defaults to CV_CLASSIFIER_DIR)")
    parser.add_argument("--force", action="store_true", help="re-download even when verified")
    args = parser.parse_args()

    target_dir = Path(args.dir) if args.dir else default_target_dir()
    target_dir.mkdir(parents=True, exist_ok=True)

    failures = 0
    for name, expected in ARTIFACTS.items():
        target = target_dir / name
        ok, reason = verify(target, expected)
        if ok and not args.force:
            print(f"OK    {name} — already {reason}")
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
        print(f"\n{failures} artifact(s) failed. Classifier stays unavailable until all download.")
        return 1
    print(f"\nClassifier artifacts ready in {target_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
