"""Temporary-SQLite checks for QRY-5 Part C (redo prompts and takes).

Run from backend: python scripts/check_redo_prompts.py
"""

import concurrent.futures
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
TEST_ROOT = Path(tempfile.mkdtemp(prefix="imgqa-redo-prompts-"))
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["DATABASE_URL"] = f"sqlite:///{(TEST_ROOT / 'app.db').as_posix()}"
os.environ["QUERY_SESSION_DIR"] = str(TEST_ROOT / "app-files")

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import inspect  # noqa: E402

from app.main import app  # noqa: E402
from app.routes import query_runs as run_routes  # noqa: E402
from app.routes import query_sessions as session_routes  # noqa: E402
from app.services import query_redo, query_runs  # noqa: E402
from app.services.database import get_engine  # noqa: E402
from app.services.query_redo import QueryRedoStore  # noqa: E402
from app.services.query_runs import QueryRunStore  # noqa: E402
from app.services.query_sessions import QuerySessionStore  # noqa: E402

PNG_1 = cv2.imencode(".png", np.full((48, 48, 3), 50, dtype=np.uint8))[1].tobytes()
PNG_2 = cv2.imencode(".png", np.full((48, 48, 3), 120, dtype=np.uint8))[1].tobytes()


def check(label: str, condition: bool) -> None:
    print(f"{'PASS' if condition else 'FAIL'}  {label}", flush=True)
    if not condition:
        raise SystemExit(1)


def install_fake_detector() -> None:
    query_runs.preprocess.prepare = lambda data, **_k: SimpleNamespace(
        status="ok",
        error=None,
        image=np.zeros((20, 30, 3), dtype=np.uint8),
        geometry=lambda: {"width": 30, "height": 20},
    )
    query_runs.detector.readiness = lambda: {"ready": True, "status": "ready"}
    query_runs.detector.detect = lambda image, *, geometry=None: {"status": "ok", "detections": []}


def test_migration(root: Path) -> None:
    db_path = root / "mig_redo.db"
    config = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parent.parent / "alembic"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")

    command.upgrade(config, "0008_query_user_decisions")
    command.upgrade(config, "head")
    engine = get_engine(f"sqlite:///{db_path.as_posix()}")
    tables = set(inspect(engine).get_table_names())
    check("0009 creates redo tables", {"query_redo_counters", "query_redo_prompts", "query_redo_takes"}.issubset(tables))

    command.downgrade(config, "0008_query_user_decisions")
    tables_down = set(inspect(engine).get_table_names())
    check("0009 downgrade drops only redo tables", "query_redo_prompts" not in tables_down and "query_sessions" in tables_down)

    command.upgrade(config, "head")
    engine.dispose()


def main() -> None:
    test_migration(TEST_ROOT)

    files_root = TEST_ROOT / "files"
    db_path = TEST_ROOT / "redo.db"
    session_store = QuerySessionStore(files_root, db_path=db_path)
    run_store = QueryRunStore(db_path=db_path)
    redo_store = QueryRedoStore(files_root, db_path=db_path)
    session_routes.store = session_store
    query_runs.store = run_store
    query_runs.session_store = session_store
    query_redo.store = redo_store
    run_routes.queue.enqueue = lambda _job_id: "local"
    install_fake_detector()

    with TestClient(app) as client:
        s1 = client.post("/api/query-sessions", json={"title": "Redo"}).json()
        s2 = client.post("/api/query-sessions", json={"title": "Other"}).json()

        m1 = client.post(
            f"/api/query-sessions/{s1['id']}/master-shots",
            files=[("files", ("master-a.png", PNG_1, "image/png")), ("files", ("master-b.png", PNG_2, "image/png"))],
        ).json()["added"]
        shots = client.post(
            f"/api/query-sessions/{s1['id']}/shots",
            files=[
                ("files", ("shot-1.png", PNG_1, "image/png")),
                ("files", ("shot-2.png", PNG_1, "image/png")),
                ("files", ("shot-3.png", PNG_1, "image/png")),
            ],
        ).json()["added"]
        other_shot = client.post(
            f"/api/query-sessions/{s2['id']}/shots",
            files=[("files", ("other-shot.png", PNG_1, "image/png"))],
        ).json()["added"][0]

        run = client.post(f"/api/query-sessions/{s1['id']}/runs", json={}).json()
        query_runs.execute_run(run["id"])

        # Assign shot-1 & shot-2 to master-a, shot-3 to master-b; give shot-1 a reason
        client.patch(f"/api/query-sessions/{s1['id']}/runs/latest/results/{shots[0]['id']}", json={"master_id": m1[0]["id"], "reason": "Missing hat"})
        client.patch(f"/api/query-sessions/{s1['id']}/runs/latest/results/{shots[1]['id']}", json={"master_id": m1[0]["id"]})
        client.patch(f"/api/query-sessions/{s1['id']}/runs/latest/results/{shots[2]['id']}", json={"master_id": m1[1]["id"]})

        # Empty list
        check("GET redo-prompts starts empty", client.get(f"/api/query-sessions/{s1['id']}/redo-prompts").json() == {"items": []})

        # Validation failures
        dup = client.post(f"/api/query-sessions/{s1['id']}/redo-prompts", json={"mode": "individual", "file_ids": [shots[0]["id"], shots[0]["id"]]})
        check("duplicate file_ids rejected with 422", dup.status_code == 422)

        non_shot = client.post(f"/api/query-sessions/{s1['id']}/redo-prompts", json={"mode": "individual", "file_ids": [m1[0]["id"]]})
        check("master id rejected as file_id with 422", non_shot.status_code == 422)

        foreign = client.post(f"/api/query-sessions/{s1['id']}/redo-prompts", json={"mode": "individual", "file_ids": [other_shot["id"]]})
        check("foreign shot rejected with 422", foreign.status_code == 422)

        too_many = client.post(f"/api/query-sessions/{s1['id']}/redo-prompts", json={"mode": "individual", "file_ids": [f"f{i}" for i in range(201)]})
        check("over 200 file_ids rejected with 422", too_many.status_code == 422)

        bad_batch_single = client.post(f"/api/query-sessions/{s1['id']}/redo-prompts", json={"mode": "batch", "file_ids": [shots[0]["id"]]})
        check("batch with 1 shot rejected with exact message", bad_batch_single.status_code == 422 and bad_batch_single.json()["detail"] == "Batch needs shots from the same master.")

        bad_batch_diff = client.post(f"/api/query-sessions/{s1['id']}/redo-prompts", json={"mode": "batch", "file_ids": [shots[0]["id"], shots[2]["id"]]})
        check("batch with different masters rejected with exact message", bad_batch_diff.status_code == 422 and bad_batch_diff.json()["detail"] == "Batch needs shots from the same master.")

        # Individual creation uses deterministic template and monotonic codes
        ind = client.post(
            f"/api/query-sessions/{s1['id']}/redo-prompts",
            json={"mode": "individual", "file_ids": [shots[0]["id"], shots[1]["id"]], "instruction": "Match warm light"},
        )
        check("individual creates 2 prompts with 201 and codes R-001, R-002", ind.status_code == 201 and [p["code"] for p in ind.json()["items"]] == ["R-001", "R-002"])
        p1, p2 = ind.json()["items"]
        check("R-001 text includes shot, master, reason, instruction", "shot-1.png" in p1["text"] and "master-a.png" in p1["text"] and "Missing hat" in p1["text"] and "Match warm light" in p1["text"])
        check("R-002 omits missing reason cleanly", "Issue:" not in p2["text"] and "shot-2.png" in p2["text"])

        # Delete R-002, then create batch -> code is R-003 (never reuses R-002!)
        check("DELETE prompt returns 204", client.delete(f"/api/query-sessions/{s1['id']}/redo-prompts/{p2['id']}").status_code == 204)
        batch = client.post(
            f"/api/query-sessions/{s1['id']}/redo-prompts",
            json={"mode": "batch", "file_ids": [shots[0]["id"], shots[1]["id"]]},
        )
        check("batch creates R-003 without reusing deleted R-002", batch.status_code == 201 and batch.json()["items"][0]["code"] == "R-003" and batch.json()["items"][0]["mode"] == "batch")

        # Concurrent creations get unique codes
        def create_one(_i: int):
            return client.post(f"/api/query-sessions/{s1['id']}/redo-prompts", json={"mode": "individual", "file_ids": [shots[0]["id"]]}).json()["items"][0]["code"]

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            race_codes = sorted(executor.map(create_one, range(2)))
        check("concurrent creations never duplicate codes", race_codes == ["R-004", "R-005"])

        # GET returns oldest first
        listed_codes = [p["code"] for p in client.get(f"/api/query-sessions/{s1['id']}/redo-prompts").json()["items"]]
        check("GET returns oldest first", listed_codes == ["R-001", "R-003", "R-004", "R-005"])

        # PATCH text
        patched = client.patch(f"/api/query-sessions/{s1['id']}/redo-prompts/{p1['id']}", json={"text": "Custom prompt"})
        check("PATCH updates prompt text", patched.status_code == 200 and patched.json()["text"] == "Custom prompt")

        # Upload takes: take 2 & take 3, reject bad file
        up = client.post(
            f"/api/query-sessions/{s1['id']}/redo-prompts/{p1['id']}/takes",
            files=[
                ("files", ("bad.txt", b"hello", "text/plain")),
                ("files", ("t2.png", PNG_1, "image/png")),
                ("files", ("t3.png", PNG_2, "image/png")),
            ],
        )
        check("upload adds take 2 & take 3 and rejects bad file", up.status_code == 200 and [t["take"] for t in up.json()["added"]] == [2, 3] and len(up.json()["rejected"]) == 1)
        t2, t3 = up.json()["added"]

        # GET take works only inside its own session & prompt
        check("GET take serves image bytes", client.get(t2["url"]).status_code == 200 and client.get(t2["url"]).content == PNG_1)
        check("GET take cross-session returns 404", client.get(f"/api/query-sessions/{s2['id']}/redo-prompts/{p1['id']}/takes/{t2['id']}").status_code == 404)
        p3 = batch.json()["items"][0]
        check("GET take cross-prompt returns 404", client.get(f"/api/query-sessions/{s1['id']}/redo-prompts/{p3['id']}/takes/{t2['id']}").status_code == 404)

        # Deleting a shot does not break its prompt
        client.delete(f"/api/query-sessions/{s1['id']}/files/{shots[0]['id']}")
        after_shot_del = client.get(f"/api/query-sessions/{s1['id']}/redo-prompts").json()["items"][0]
        check("deleting shot preserves prompt and file_ids", after_shot_del["id"] == p1["id"] and shots[0]["id"] in after_shot_del["file_ids"])

        # Deleting prompt deletes its files on disk
        t2_disk = redo_store.take_path(redo_store.get_take(s1["id"], p1["id"], t2["id"]))
        check("take file exists on disk before delete", t2_disk.is_file())
        check("DELETE prompt with takes returns 204", client.delete(f"/api/query-sessions/{s1['id']}/redo-prompts/{p1['id']}").status_code == 204)
        check("take file removed from disk on prompt delete", not t2_disk.exists())

        # Deleting session removes remaining take files on disk
        up_batch = client.post(
            f"/api/query-sessions/{s1['id']}/redo-prompts/{p3['id']}/takes",
            files=[("files", ("batch-t2.png", PNG_1, "image/png"))],
        ).json()["added"][0]
        batch_disk = redo_store.take_path(redo_store.get_take(s1["id"], p3["id"], up_batch["id"]))
        check("DELETE session removes prompt take files on disk", client.delete(f"/api/query-sessions/{s1['id']}").status_code == 204 and not batch_disk.exists())

    redo_store.close()
    run_store.close()
    session_store.close()
    print("All redo-prompt checks passed.")


if __name__ == "__main__":
    main()
