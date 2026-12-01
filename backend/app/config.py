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
