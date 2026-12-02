from pathlib import Path

from app.config import BATCH_DIR, SESSION_DIR
from app.services.batches import BatchStore
from app.services.sessions import SessionStore

batch_store = BatchStore(BATCH_DIR)
session_store = SessionStore(SESSION_DIR)
