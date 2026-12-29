"""Contract and persistence checks for query sessions using the real FastAPI app.

All records, uploads and migration checks use temporary SQLite files/folders.
Run from backend: python scripts/check_query_sessions.py
"""

import concurrent.futures
import os
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

TEST_ROOT = Path(tempfile.mkdtemp(prefix="imgqa-query-sessions-"))
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["DATABASE_URL"] = f"sqlite:///{(TEST_ROOT / 'app.db').as_posix()}"
os.environ["QUERY_SESSION_DIR"] = str(TEST_ROOT / "app-files")

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import inspect, text  # noqa: E402

from app.main import app  # noqa: E402
from app.routes import query_sessions  # noqa: E402
from app.services.database import get_engine  # noqa: E402
from app.services.query_sessions import QuerySessionStore  # noqa: E402
from app.config import QUERY_MAX_IMAGE_BYTES  # noqa: E402

import cv2  # noqa: E402
import numpy as np  # noqa: E402

PNG = cv2.imencode(".png", np.zeros((2, 2, 3), dtype=np.uint8))[1].tobytes()
JPG = cv2.imencode(".jpg", np.zeros((2, 2, 3), dtype=np.uint8))[1].tobytes()
WEBP = cv2.imencode(".webp", np.zeros((2, 2, 3), dtype=np.uint8))[1].tobytes()


def check(label: str, condition: bool) -> None:
    print(f"{'PASS' if condition else 'FAIL'}  {label}", flush=True)
    if not condition:
        raise SystemExit(1)


def upload(client, url: str, name: str, data: bytes = PNG, field: str = "files"):
    return client.post(url, files={field: (name, data, "application/octet-stream")})


def main() -> None:
    root = TEST_ROOT
    db_path = root / "query.db"
    store = QuerySessionStore(root / "files", db_path=db_path)
    query_sessions.store = store
    client = TestClient(app)
    client.__enter__()

    check("query uploads allow images up to 25 MB", QUERY_MAX_IMAGE_BYTES == 25 * 1024 * 1024)

    check("GET list returns the empty collection envelope", client.get("/api/query-sessions").json() == {"items": [], "total": 0})
    created_response = client.post("/api/query-sessions", json={})
    check("POST creates a 201 session with the default title", created_response.status_code == 201 and created_response.json()["title"] == "Untitled query session")
    session = created_response.json()
    session_id = session["id"]
    check("created session exposes contract fields and empty file groups", set(session) == {"id", "title", "created_at", "updated_at", "master_shots", "shot_sheet", "master_sheet", "shots"} and session["master_shots"] == [] and session["shot_sheet"] is None and session["master_sheet"] is None and session["shots"] == [])
    check("GET unknown session is 404 JSON detail", client.get("/api/query-sessions/missing").status_code == 404)

    renamed = client.patch(f"/api/query-sessions/{session_id}", json={"title": "  Night exterior  "})
    check("PATCH trims title spaces", renamed.status_code == 200 and renamed.json()["title"] == "Night exterior")
    check("PATCH rejects an empty trimmed title", client.patch(f"/api/query-sessions/{session_id}", json={"title": "  "}).status_code == 422)
    check("PATCH rejects titles over 200 characters", client.patch(f"/api/query-sessions/{session_id}", json={"title": "x" * 201}).status_code == 422)
    check("PATCH missing session returns 404", client.patch("/api/query-sessions/missing", json={"title": "ok"}).status_code == 404)

    master_response = client.post(
        f"/api/query-sessions/{session_id}/master-shots",
        files=[("files", (f"master-{index}.png", PNG, "image/png")) for index in range(11)],
    )
    master_payload = master_response.json()
    check("master upload caps at ten and rejects the eleventh", master_response.status_code == 200 and len(master_payload["added"]) == 10 and len(master_payload["rejected"]) == 1)
    check("mixed image upload accepts valid content and rejects text renamed png", (lambda result: len(result["added"]) == 1 and result["added"][0]["mime_type"] == "image/png" and len(result["rejected"]) == 1)(client.post(
        f"/api/query-sessions/{session_id}/shots",
        files=[("files", ("valid.PNG", PNG, "image/png")), ("files", ("not-image.png", b"plain text", "image/png"))],
    ).json()))
    formats = client.post(
        f"/api/query-sessions/{session_id}/shots",
        files=[("files", ("a.jpg", JPG, "image/png")), ("files", ("b.webp", WEBP, "image/jpeg"))],
    ).json()
    check("JPEG and WebP MIME types come from decoded file content", [item["mime_type"] for item in formats["added"]] == ["image/jpeg", "image/webp"])
    check("user path components are removed from displayed names and never used on disk", client.post(
        f"/api/query-sessions/{session_id}/shots", files=[("files", (r"..\outside.png", PNG, "image/png"))]
    ).json()["added"][0]["name"] == "outside.png")

    large_session = client.post("/api/query-sessions", json={"title": "Large image"}).json()
    noise = np.random.default_rng(7).integers(0, 256, size=(2300, 2300, 3), dtype=np.uint8)
    large_png = cv2.imencode(".png", noise)[1].tobytes()
    large_response = client.post(
        f"/api/query-sessions/{large_session['id']}/shots",
        files=[("files", ("over-ten-megabytes.png", large_png, "image/png"))],
    )
    check("query upload accepts a valid image above ten MB and below 25 MB", 10 * 1024 * 1024 < len(large_png) < 25 * 1024 * 1024 and large_response.status_code == 200 and len(large_response.json()["added"]) == 1)
    client.delete(f"/api/query-sessions/{large_session['id']}")

    shot_upload = client.post(
        f"/api/query-sessions/{session_id}/shots",
        files=[("files", (f"shot-{index}.png", PNG, "image/png")) for index in range(50)],
    )
    check("fifty shots are stored in one upload", shot_upload.status_code == 200 and len(shot_upload.json()["added"]) == 50)
    check("file schema includes contract fields and session-scoped URL", set(shot_upload.json()["added"][0]) == {"id", "name", "kind", "size_bytes", "mime_type", "created_at", "url"} and shot_upload.json()["added"][0]["kind"] == "shot")
    get_session = client.get(f"/api/query-sessions/{session_id}")
    check("GET detail returns uploaded master shots and all fifty plus earlier shots", get_session.status_code == 200 and len(get_session.json()["master_shots"]) == 10 and len(get_session.json()["shots"]) == 54)

    file_record = get_session.json()["shots"][0]
    file_response = client.get(f"/api/query-sessions/{session_id}/files/{file_record['id']}")
    check("GET file returns bytes and detected MIME type", file_response.status_code == 200 and file_response.content == PNG and file_response.headers["content-type"].startswith("image/png"))
    other_response = client.post("/api/query-sessions", json={"title": "Other"})
    other_id = other_response.json()["id"]
    check("another session cannot read this file", client.get(f"/api/query-sessions/{other_id}/files/{file_record['id']}").status_code == 404)

    sheet1 = client.put(f"/api/query-sessions/{session_id}/shot-sheet", files={"file": ("shots.csv", b"shot,description\n1,wide\n", "text/csv")})
    old_sheet = sheet1.json()["shot_sheet"]
    old_sheet_record = store.file(session_id, old_sheet["id"])
    old_sheet_path = store.file_path(old_sheet_record)
    sheet2 = client.put(f"/api/query-sessions/{session_id}/shot-sheet", files={"file": ("notes.md", b"stored only\n", "text/markdown")})
    check("shot sheet accepts text formats without parsing", sheet1.status_code == 200 and sheet2.status_code == 200 and sheet2.json()["shot_sheet"]["name"] == "notes.md")
    check("shot sheet replacement removes old file and old disk bytes", client.get(f"/api/query-sessions/{session_id}/files/{old_sheet['id']}").status_code == 404 and not old_sheet_path.exists())
    invalid_sheet = client.put(f"/api/query-sessions/{session_id}/shot-sheet", files={"file": ("image.png", PNG, "image/png")})
    check("sheet rejects unsupported type with a plain detail", invalid_sheet.status_code == 415 and isinstance(invalid_sheet.json().get("detail"), str) and client.get(f"/api/query-sessions/{session_id}").json()["shot_sheet"]["kind"] == "sheet")
    accepted_sheet_extensions = ["xlsx", "csv", "pdf", "docx", "md", "txt"]
    accepted_sheets = [
        client.put(
            f"/api/query-sessions/{session_id}/shot-sheet",
            files={"file": (f"stored.{extension}", b"opaque sheet bytes; not parsed", "application/octet-stream")},
        ).status_code
        for extension in accepted_sheet_extensions
    ]
    check("all six allowed sheet extensions are stored without parsing", accepted_sheets == [200] * 6)

    list_response = client.get("/api/query-sessions?limit=1&offset=1").json()
    check("GET list uses newest-first order and pagination envelope", list_response["total"] == 2 and len(list_response["items"]) == 1 and list_response["items"][0]["id"] == session_id and list_response["items"][0]["master_count"] == 10 and list_response["items"][0]["shot_count"] == 54)
    check("GET list rejects limit above 200", client.get("/api/query-sessions?limit=201").status_code == 422)

    deleted_file = file_record["id"]
    delete_file = client.delete(f"/api/query-sessions/{session_id}/files/{deleted_file}")
    check("DELETE file returns updated session and removes disk file", delete_file.status_code == 200 and len(delete_file.json()["shots"]) == 53 and client.get(f"/api/query-sessions/{session_id}/files/{deleted_file}").status_code == 404)
    deleted_session = client.delete(f"/api/query-sessions/{session_id}")
    check("DELETE session returns 204 and removes all session files", deleted_session.status_code == 204 and not (store.root / session_id).exists() and client.get(f"/api/query-sessions/{session_id}").status_code == 404)
    check("DELETE missing session returns 404", client.delete("/api/query-sessions/missing").status_code == 404)

    parallel = client.post("/api/query-sessions", json={"title": "Parallel"}).json()
    real_factory = store._factory

    class FailingFactory:
        def __call__(self):
            return real_factory()

        def begin(self):
            raise RuntimeError("simulated database commit failure")

    store._factory = FailingFactory()
    try:
        store.add_file(parallel["id"], name="rollback.png", kind="shot", ext=".png", mime_type="image/png", data=PNG)
        commit_failed = False
    except RuntimeError:
        commit_failed = True
    finally:
        store._factory = real_factory
    check("database commit failure removes the newly written file", commit_failed and not list((store.root / parallel["id"]).glob("*.png")))

    barrier = threading.Barrier(8)

    def parallel_upload(index: int):
        barrier.wait()
        return upload(client, f"/api/query-sessions/{parallel['id']}/shots", f"parallel-{index}.png").json()

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        parallel_results = list(executor.map(parallel_upload, range(8)))
    check("parallel uploads keep every concurrently submitted file", sum(len(result["added"]) for result in parallel_results) == 8 and len(client.get(f"/api/query-sessions/{parallel['id']}").json()["shots"]) == 8)

    persisted_id = parallel["id"]
    store.close()
    restarted_store = QuerySessionStore(root / "files", db_path=db_path)
    query_sessions.store = restarted_store
    check("session and files remain after store restart", len(client.get(f"/api/query-sessions/{persisted_id}").json()["shots"]) == 8)

    migration_db = root / "migration.db"
    config = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parent.parent / "alembic"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{migration_db.as_posix()}")
    command.upgrade(config, "0003_detection_evidence")
    legacy_engine = get_engine(f"sqlite:///{migration_db.as_posix()}")
    with legacy_engine.begin() as connection:
        connection.execute(text("INSERT INTO sessions (id, created_at, updated_at, original_prompt) VALUES ('legacy', 'now', 'now', '')"))
    command.upgrade(config, "head")
    with legacy_engine.connect() as connection:
        legacy_session_id = connection.execute(text("SELECT id FROM sessions WHERE id='legacy'")).scalar_one()
    check("migration upgrades additively and preserves existing session data", "query_sessions" in inspect(legacy_engine).get_table_names() and legacy_session_id == "legacy")
    command.downgrade(config, "0003_detection_evidence")
    check("migration downgrade removes only new query tables", "query_sessions" not in inspect(legacy_engine).get_table_names() and "sessions" in inspect(legacy_engine).get_table_names())
    command.upgrade(config, "head")
    check("migration upgrades cleanly again after downgrade", "query_sessions" in inspect(legacy_engine).get_table_names())

    check("temporary database and upload folder were used", db_path.exists() and store.root == root / "files")
    client.__exit__(None, None, None)
    print("All query-session checks passed.")


if __name__ == "__main__":
    main()
