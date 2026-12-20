import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")

ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024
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
YOLO_ENABLED = os.getenv("YOLO_ENABLED", "true").strip().lower() not in {"0", "false", "no"}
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
YOLO_MODEL = os.getenv("YOLO_MODEL", "yolov8n.pt").strip() or "yolov8n.pt"
YOLO_SEG_MODEL = os.getenv("YOLO_SEG_MODEL", "yolov8n-seg.pt").strip() or "yolov8n-seg.pt"
OCR_MIN_CONFIDENCE = float(os.getenv("OCR_MIN_CONFIDENCE", "0.5"))
CV_ANALYSIS_CACHE_TTL_SECONDS = int(os.getenv("CV_ANALYSIS_CACHE_TTL_SECONDS", "86400"))

# Visual-intelligence foundation (M1).
CV_PIPELINE_VERSION = os.getenv("CV_PIPELINE_VERSION", "1.0").strip() or "1.0"
CV_MODEL_DIR = Path(os.getenv("CV_MODEL_DIR", str(DATA_DIR / "models")))
CV_DETECTION_CONFIDENCE = min(
    0.99, max(0.01, float(os.getenv("CV_DETECTION_CONFIDENCE", "0.25")))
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
