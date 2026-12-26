import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")

ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024
QUERY_MAX_IMAGE_BYTES = 25 * 1024 * 1024
MIN_PROMPT_CHARS = 10
MAX_PROMPT_CHARS = 8000
ALLOWED_ORIGINS = (
    os.getenv("ALLOWED_ORIGINS")
    or os.getenv("CORS_ORIGINS")
    or "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080"
).split(",")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
GEMINI_API_BASE = os.getenv(
    "GEMINI_API_BASE", "https://generativelanguage.googleapis.com"
).rstrip("/")
GEMINI_TIMEOUT_SECONDS = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "120"))

DATA_DIR = BACKEND_DIR / ".data"
SESSION_DIR = DATA_DIR / "sessions"
PROJECT_DIR = DATA_DIR / "projects"
BATCH_DIR = DATA_DIR / "batches"
QUERY_SESSION_DIR = Path(os.getenv("QUERY_SESSION_DIR", str(DATA_DIR / "query-sessions")))

_EXPLICIT_DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
DATABASE_URL = _EXPLICIT_DATABASE_URL or (
    f"sqlite:///{(DATA_DIR / 'imgqa.db').as_posix()}"
)
REDIS_URL = os.getenv("REDIS_URL", "").strip()

CHAT_HISTORY_MESSAGES = int(os.getenv("CHAT_HISTORY_MESSAGES", "12"))
CHAT_MAX_IMAGES = int(os.getenv("CHAT_MAX_IMAGES", "8"))
CHAT_RECENT_GENERATED = int(os.getenv("CHAT_RECENT_GENERATED", "3"))

MAX_DOCUMENT_BYTES = int(os.getenv("MAX_DOCUMENT_BYTES", str(25 * 1024 * 1024)))
DOC_CONTEXT_CHAR_CAP = int(os.getenv("DOC_CONTEXT_CHAR_CAP", "16000"))
DOC_EXCERPT_CHAR_CAP = int(os.getenv("DOC_EXCERPT_CHAR_CAP", "4000"))

# Local computer vision engine. Heavy models load lazily and degrade to
# "unavailable" evidence instead of failing the whole pipeline.
CV_ENABLED = os.getenv("CV_ENABLED", "true").strip().lower() not in {"0", "false", "no"}
CV_DEVICE = os.getenv("CV_DEVICE", "auto").strip() or "auto"
CV_WORKER_CONCURRENCY = max(1, int(os.getenv("CV_WORKER_CONCURRENCY", "1")))
CV_IMAGE_MAX_DIMENSION = max(256, int(os.getenv("CV_IMAGE_MAX_DIMENSION", "2048")))
CV_BATCH_SIZE = max(1, int(os.getenv("CV_BATCH_SIZE", "1")))
CV_AUTO_ANALYZE_QUERY = os.getenv("CV_AUTO_ANALYZE_QUERY", "true").strip().lower() not in {
    "0",
    "false",
    "no",
}
OCR_ENABLED = os.getenv("OCR_ENABLED", "true").strip().lower() not in {"0", "false", "no"}
_LEGACY_YOLO_ENABLED = os.getenv("YOLO_ENABLED", "true").strip().lower()
CV_DETECTION_ENABLED = (
    os.getenv("CV_DETECTION_ENABLED", _LEGACY_YOLO_ENABLED).strip().lower()
    not in {"0", "false", "no"}
)
# Compatibility alias: YOLO_ENABLED=false still disables object detection.
YOLO_ENABLED = CV_DETECTION_ENABLED
SEGMENTATION_ENABLED = os.getenv("SEGMENTATION_ENABLED", "false").strip().lower() not in {
    "0",
    "false",
    "no",
}
MEDIAPIPE_ENABLED = os.getenv("MEDIAPIPE_ENABLED", "true").strip().lower() not in {
    "0",
    "false",
    "no",
}
DEPTH_ESTIMATION_ENABLED = os.getenv("DEPTH_ESTIMATION_ENABLED", "false").strip().lower() in {
    "1",
    "true",
    "yes",
}
YOLO_SEG_MODEL = os.getenv("YOLO_SEG_MODEL", "yolov8n-seg.pt").strip() or "yolov8n-seg.pt"
OCR_MIN_CONFIDENCE = float(os.getenv("OCR_MIN_CONFIDENCE", "0.5"))
CV_ANALYSIS_CACHE_TTL_SECONDS = int(os.getenv("CV_ANALYSIS_CACHE_TTL_SECONDS", "86400"))

# Visual-intelligence foundation (M1) and object detection contract (M3.2).
CV_PIPELINE_VERSION = os.getenv("CV_PIPELINE_VERSION", "1.1").strip() or "1.1"
CV_MODEL_DIR = Path(os.getenv("CV_MODEL_DIR", str(DATA_DIR / "models")))
CV_DETECTION_CONFIDENCE = min(
    0.99, max(0.01, float(os.getenv("CV_DETECTION_CONFIDENCE", "0.25")))
)
CV_DETECTION_MODEL_ID = (
    os.getenv("CV_DETECTION_MODEL_ID", "yolox-nano-onnx-0.1.1rc0").strip()
    or "yolox-nano-onnx-0.1.1rc0"
)
CV_DETECTION_MODEL_VERSION = (
    os.getenv("CV_DETECTION_MODEL_VERSION", "0.1.1rc0").strip() or "0.1.1rc0"
)
CV_DETECTION_MODEL_DIR = Path(
    os.getenv("CV_DETECTION_MODEL_DIR", str(CV_MODEL_DIR / "detection"))
)
CV_DETECTION_ARTIFACT = (
    os.getenv("CV_DETECTION_ARTIFACT", "yolox_nano.onnx").strip() or "yolox_nano.onnx"
)
CV_DETECTION_SHA256 = (
    os.getenv(
        "CV_DETECTION_SHA256",
        "c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d",
    ).strip()
    or "c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d"
).lower()
CV_DETECTION_ARTIFACT_SIZE_BYTES = 3659407
CV_DETECTION_LICENSE = (
    os.getenv("CV_DETECTION_LICENSE", "Apache-2.0").strip() or "Apache-2.0"
)
CV_DETECTION_LICENSE_NOTE = (
    "Megvii-BaseDetection/YOLOX repository is Apache-2.0; release asset 0.1.1rc0 "
    "has no separate LICENSE file — verify exact weight provenance before commercial deployment."
)
CV_DETECTION_SOURCE = (
    os.getenv(
        "CV_DETECTION_SOURCE",
        "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.onnx",
    ).strip()
    or "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.onnx"
)
CV_DETECTION_CANDIDATE_FLOOR = min(
    CV_DETECTION_CONFIDENCE,
    max(0.001, float(os.getenv("CV_DETECTION_CANDIDATE_FLOOR", "0.05"))),
)
CV_DETECTION_MIN_SIZE_PX = max(0, int(os.getenv("CV_DETECTION_MIN_SIZE_PX", "16")))
CV_DETECTION_NMS_IOU = min(
    0.95, max(0.05, float(os.getenv("CV_DETECTION_NMS_IOU", "0.45")))
)
CV_DETECTION_MAX_DETECTIONS = max(1, int(os.getenv("CV_DETECTION_MAX_DETECTIONS", "80")))
CV_DETECTION_CLASSES_RAW = os.getenv("CV_DETECTION_CLASSES", "").strip()


def _parse_detection_classes(raw: str) -> tuple[list[str], list[str]]:
    allowlist: list[str] = []
    denylist: list[str] = []
    for token in raw.split(","):
        value = token.strip().lower()
        if not value:
            continue
        if value[0] in {"-", "!"}:
            name = value[1:].strip()
            if name:
                denylist.append(name)
        else:
            allowlist.append(value)
    return sorted(set(allowlist)), sorted(set(denylist))


CV_DETECTION_CLASSES, CV_DETECTION_CLASS_DENYLIST = _parse_detection_classes(
    CV_DETECTION_CLASSES_RAW
)
# Legacy Ultralytics config name retained for configuration compatibility only.
# The M3.2 detector uses the pinned local ONNX artifact and never auto-downloads.
YOLO_MODEL = (
    os.getenv("YOLO_MODEL", CV_DETECTION_ARTIFACT).strip() or CV_DETECTION_ARTIFACT
)
CV_SEGMENTATION_CONFIDENCE = min(
    0.99, max(0.01, float(os.getenv("CV_SEGMENTATION_CONFIDENCE", "0.25")))
)
CV_INFERENCE_IMAGE_SIZE = max(320, int(os.getenv("CV_INFERENCE_IMAGE_SIZE", "960")))
CV_PROCESSING_TIMEOUT_SECONDS = max(
    5.0, float(os.getenv("CV_PROCESSING_TIMEOUT_SECONDS", "120"))
)

# Visual-intelligence content classification (M2). Asset-role classification
# is metadata-only and has no toggle; content classification is optional and
# falls back to deterministic OpenCV measurements when the model is absent.
CV_CLASSIFICATION_ENABLED = os.getenv("CV_CLASSIFICATION_ENABLED", "true").strip().lower() not in {
    "0",
    "false",
    "no",
}
CV_CLASSIFIER_DIR = Path(os.getenv("CV_CLASSIFIER_DIR", str(CV_MODEL_DIR / "clip")))
CV_CLASSIFICATION_MIN_CONFIDENCE = min(
    0.99, max(0.5, float(os.getenv("CV_CLASSIFICATION_MIN_CONFIDENCE", "0.65")))
)
CV_CLASSIFICATION_MODEL_ID = (
    os.getenv("CV_CLASSIFICATION_MODEL_ID", "clip-vit-base-patch32-int8").strip()
    or "clip-vit-base-patch32-int8"
)
CV_CLASSIFICATION_PROMPT_VERSION = (
    os.getenv("CV_CLASSIFICATION_PROMPT_VERSION", "v1").strip() or "v1"
)

JOB_QUEUE_KEY = os.getenv("JOB_QUEUE_KEY", "imgqa:jobs")
JOB_WORKER_ENABLED = os.getenv("JOB_WORKER_ENABLED", "true").strip().lower() not in {
    "0",
    "false",
    "no",
}
