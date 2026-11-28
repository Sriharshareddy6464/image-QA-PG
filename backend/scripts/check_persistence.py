"""Verify SQLite-backed sessions survive a store/process re-open.

Run: backend/.venv/Scripts/python.exe backend/scripts/check_persistence.py
"""

import base64
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.sessions import SessionStore  # noqa: E402

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def check(label: str, condition: bool) -> None:
    print(f"{'PASS' if condition else 'FAIL'}  {label}")
    if not condition:
        raise SystemExit(1)


def main() -> None:
    root = Path(tempfile.mkdtemp(prefix="imgqa-persist-")) / "sessions"
    store = SessionStore(root)
    session = store.create()
    store.set_prompt(session, "Hero walks through the market at dusk.")
    character = store.add_asset(
        session, role="character", filename="hero.png", mime_type="image/png", data=PNG
    )
    generated = store.add_asset(
        session, role="generated", filename="frame.png", mime_type="image/png", data=PNG
    )
    store.append_message(session, role="user", text="Is the character correct?", asset_ids=[generated.id])
    store.append_message(session, role="assistant", text="Yes, the costume matches.")
    session_id = session.id
    store.close()

    reopened = SessionStore(root)
    state = reopened.get(session_id)
    check("session rebuilt after re-open", state is not None and state.id == session_id)
    check("prompt persisted", state.original_prompt == "Hero walks through the market at dusk.")
    check("assets persisted in order", [a.id for a in state.assets] == [character.id, generated.id])
    check("messages persisted in order", [m.role for m in state.messages] == ["user", "assistant"])
    check("message attachment persisted", state.messages[0].asset_ids == [generated.id])
    check("image bytes readable", reopened.read_asset(state, state.assets[0]) == PNG)

    listings, total = reopened.list_summaries(limit=20, offset=0)
    check("list returns session", total == 1 and len(listings) == 1)
    check("title from first user message", listings[0].title == "Is the character correct?")
    check("counts are real", (listings[0].asset_count, listings[0].message_count, listings[0].report_count) == (2, 2, 0))
    check("updated_at reached message time", state.updated_at >= state.created_at)

    reopened.delete(session_id)
    check("delete removes session", reopened.get(session_id) is None)
    check("delete removes listing", reopened.list_summaries(1, 0)[1] == 0)
    check("asset directory removed", not (root / session_id).exists())
    reopened.close()
    print("\nPersistence check complete.")


if __name__ == "__main__":
    main()
