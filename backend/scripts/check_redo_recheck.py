"""Temporary-SQLite checks for FE-5 (redo take rechecks, verdicts, prompt versions).

Run from backend: python scripts/check_redo_recheck.py
Note: detector is stubbed because the read-only venv has no onnxruntime.
"""

import concurrent.futures
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
TEST_ROOT = Path(tempfile.mkdtemp(prefix="imgqa-redo-recheck-"))
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["DATABASE_URL"] = f"sqlite:///{(TEST_ROOT / 'app.db').as_posix()}"
os.environ["QUERY_SESSION_DIR"] = str(TEST_ROOT / "app-files")

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import inspect, text  # noqa: E402

from app.main import app  # noqa: E402
from app.routes import query_redo as redo_routes  # noqa: E402
from app.routes import query_runs as run_routes  # noqa: E402
from app.routes import query_sessions as session_routes  # noqa: E402
from app.services import query_redo, query_runs  # noqa: E402
from app.services.database import get_engine  # noqa: E402
from app.services.query_redo import QueryRedoStore  # noqa: E402
from app.services.query_runs import QueryRunStore  # noqa: E402
from app.services.query_sessions import QuerySessionStore  # noqa: E402

PNG_A = cv2.imencode(".png", np.full((64, 64, 3), 40, dtype=np.uint8))[1].tobytes()
PNG_B = cv2.imencode(".png", np.full((64, 64, 3), 180, dtype=np.uint8))[1].tobytes()


def check(label: str, condition: bool) -> None:
    print(f"{'PASS' if condition else 'FAIL'}  {label}", flush=True)
    if not condition:
        raise SystemExit(1)


def install_fake_detector() -> None:
    def prepare(data, **_kwargs):
        if data == b"broken":
            return SimpleNamespace(status="failed", error="Image bytes could not be decoded.", image=None, geometry=None)
        return SimpleNamespace(
            status="ok",
            error=None,
            image=np.zeros((20, 30, 3), dtype=np.uint8),
            geometry=lambda: {"width": 30, "height": 20},
        )

    query_runs.preprocess.prepare = prepare
    query_runs.detector.readiness = lambda: {"ready": True, "status": "ready"}
    query_runs.detector.detect = lambda image, *, geometry=None: {
        "status": "ok",
        "detections": [
            {"class": "person", "confidence": 0.92, "bbox_normalized": {"x_min": 0.1, "y_min": 0.2, "x_max": 0.6, "y_max": 0.8}},
        ],
    }


def test_migration(root: Path) -> None:
    db_path = root / "mig_recheck.db"
    config = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parent.parent / "alembic"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")

    command.upgrade(config, "0009_query_redo_prompts")
    engine = get_engine(f"sqlite:///{db_path.as_posix()}")
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO query_sessions (id, title, created_at, updated_at) VALUES ('s1', 'S1', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"))
        conn.execute(text("INSERT INTO query_redo_prompts (id, session_id, code, mode, file_ids_json, text, next_take, created_at, updated_at) VALUES ('p1', 's1', 'R-001', 'individual', '[\"f1\"]', 'Old text', 3, '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"))
        conn.execute(text("INSERT INTO query_redo_takes (id, prompt_id, session_id, take, name, storage_key, mime_type, size_bytes, created_at) VALUES ('t2', 'p1', 's1', 2, 't2.png', 's1/redo/p1/t2.png', 'image/png', 100, '2026-01-01T00:00:00+00:00')"))

    command.upgrade(config, "0010_query_redo_recheck")
    with engine.connect() as conn:
        vj = conn.execute(text("SELECT versions_json FROM query_redo_prompts WHERE id='p1'")).scalar()
        cs = conn.execute(text("SELECT check_status FROM query_redo_takes WHERE id='t2'")).scalar()
    versions = json.loads(vj)
    check("0010 seeds versions_json for existing prompt", len(versions) == 1 and versions[0]["for_take"] == 2 and versions[0]["text"] == "Old text")
    check("0010 defaults existing take check_status to none", cs == "none")

    command.downgrade(config, "0009_query_redo_prompts")
    cols_down = {c["name"] for c in inspect(engine).get_columns("query_redo_takes")}
    check("0010 downgrade drops only recheck columns", "check_status" not in cols_down and "take" in cols_down)

    command.upgrade(config, "head")
    engine.dispose()


def main() -> None:
    test_migration(TEST_ROOT)

    files_root = TEST_ROOT / "files"
    db_path = TEST_ROOT / "recheck.db"
    session_store = QuerySessionStore(files_root, db_path=db_path)
    run_store = QueryRunStore(db_path=db_path)
    redo_store = QueryRedoStore(files_root, db_path=db_path)
    session_routes.store = session_store
    query_runs.store = run_store
    query_runs.session_store = session_store
    query_redo.store = redo_store
    run_routes.queue.enqueue = lambda _job_id: "local"
    redo_routes.queue.enqueue = lambda _job_id: "local"
    install_fake_detector()

    with TestClient(app) as client:
        s1 = client.post("/api/query-sessions", json={"title": "Recheck"}).json()
        s2 = client.post("/api/query-sessions", json={"title": "Other"}).json()
        master = client.post(
            f"/api/query-sessions/{s1['id']}/master-shots",
            files=[("files", ("master-a.png", PNG_A, "image/png"))],
        ).json()["added"][0]
        shot = client.post(
            f"/api/query-sessions/{s1['id']}/shots",
            files=[("files", ("shot-1.png", PNG_A, "image/png"))],
        ).json()["added"][0]
        run = client.post(f"/api/query-sessions/{s1['id']}/runs", json={}).json()
        query_runs.execute_run(run["id"])

        prompt = client.post(
            f"/api/query-sessions/{s1['id']}/redo-prompts",
            json={"mode": "individual", "file_ids": [shot["id"]], "instruction": "Initial fix"},
        ).json()["items"][0]
        pid = prompt["id"]
        check("new prompt starts with version for_take=2", len(prompt["versions"]) == 1 and prompt["versions"][0]["for_take"] == 2)

        # Recheck with no takes -> 409
        check("recheck with no takes returns 409", client.post(f"/api/query-sessions/{s1['id']}/redo-prompts/{pid}/recheck").status_code == 409)
        # Next with no takes -> 409
        check("next with no takes returns 409", client.post(f"/api/query-sessions/{s1['id']}/redo-prompts/{pid}/next", json={}).status_code == 409)

        # Upload take 2
        t2 = client.post(
            f"/api/query-sessions/{s1['id']}/redo-prompts/{pid}/takes",
            files=[("files", ("take-2.png", PNG_A, "image/png"))],
        ).json()["added"][0]
        check("first uploaded take is take 2 with check_status none", t2["take"] == 2 and t2["check_status"] == "none")

        # Two simultaneous rechecks -> one 202, one 409
        def race_recheck(_i: int):
            return client.post(f"/api/query-sessions/{s1['id']}/redo-prompts/{pid}/recheck").status_code

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            statuses = sorted(executor.map(race_recheck, range(2)))
        check("two simultaneous rechecks give one 202 and one 409", statuses == [202, 409])

        # Execute recheck -> take 2 done with detections and master sort
        query_redo.execute_recheck(pid)
        after_recheck = client.get(f"/api/query-sessions/{s1['id']}/redo-prompts").json()["items"][0]
        t2_after = after_recheck["takes"][0]
        check("recheck detects and sorts take 2", t2_after["check_status"] == "done" and len(t2_after["detections"]) == 1 and t2_after["master_id"] == master["id"] and t2_after["sort_status"] == "sorted")

        # Recheck when all takes are done -> 409
        check("recheck when nothing to check returns 409", client.post(f"/api/query-sessions/{s1['id']}/redo-prompts/{pid}/recheck").status_code == 409)

        # Next when newest take not marked wrong/redo -> 409
        check("next without wrong/redo verdict returns 409", client.post(f"/api/query-sessions/{s1['id']}/redo-prompts/{pid}/next", json={}).status_code == 409)

        # Take PATCH validation
        check("PATCH take cross-session returns 404", client.patch(f"/api/query-sessions/{s2['id']}/redo-prompts/{pid}/takes/{t2['id']}", json={"verdict": "wrong"}).status_code == 404)
        check("PATCH take invalid verdict returns 422", client.patch(f"/api/query-sessions/{s1['id']}/redo-prompts/{pid}/takes/{t2['id']}", json={"verdict": "unsure"}).status_code == 422)
        check("PATCH take reason > 1000 returns 422", client.patch(f"/api/query-sessions/{s1['id']}/redo-prompts/{pid}/takes/{t2['id']}", json={"reason": "x" * 1001}).status_code == 422)

        # Mark take 2 wrong with reason -> create next (for_take=3)
        marked = client.patch(
            f"/api/query-sessions/{s1['id']}/redo-prompts/{pid}/takes/{t2['id']}",
            json={"verdict": "wrong", "reason": "Coat color still off"},
        )
        check("PATCH marks take 2 wrong with reason", marked.status_code == 200 and marked.json()["takes"][0]["verdict"] == "wrong" and marked.json()["takes"][0]["reason"] == "Coat color still off")

        # Editing prompt text after take 2 exists -> 409
        locked_edit = client.patch(
            f"/api/query-sessions/{s1['id']}/redo-prompts/{pid}",
            json={"text": "Should fail"},
        )
        check(
            "PATCH prompt text returns 409 when current version already has an image",
            locked_edit.status_code == 409
            and locked_edit.json()["detail"] == "This prompt already has its image. Make a new prompt for the next take.",
        )

        nxt = client.post(
            f"/api/query-sessions/{s1['id']}/redo-prompts/{pid}/next",
            json={"instruction": "Make coat dark navy"},
        )
        check("POST /next adds version for_take=3 and updates prompt.text", nxt.status_code == 200 and len(nxt.json()["versions"]) == 2 and nxt.json()["versions"][1]["for_take"] == 3 and nxt.json()["text"] == nxt.json()["versions"][1]["text"])
        check("next prompt text includes shot, master, last reason, instruction", "shot-1.png" in nxt.json()["text"] and "master-a.png" in nxt.json()["text"] and "Coat color still off" in nxt.json()["text"] and "Make coat dark navy" in nxt.json()["text"])

        # Editing the new pending version (before take 3 upload) succeeds without altering version 1!
        v2_edit = client.patch(
            f"/api/query-sessions/{s1['id']}/redo-prompts/{pid}",
            json={"text": "Edited prompt for take 3"},
        )
        check(
            "PATCH prompt text succeeds for pending version without touching take 2 version",
            v2_edit.status_code == 200
            and v2_edit.json()["text"] == "Edited prompt for take 3"
            and v2_edit.json()["versions"][1]["text"] == "Edited prompt for take 3"
            and v2_edit.json()["versions"][0]["text"] != "Edited prompt for take 3",
        )

        # Calling /next again before uploading take 3 -> 409
        check("second /next before image upload returns 409", client.post(f"/api/query-sessions/{s1['id']}/redo-prompts/{pid}/next", json={}).status_code == 409)

        # Upload 2 images for version for_take=3 -> get take 3 and take 4!
        up2 = client.post(
            f"/api/query-sessions/{s1['id']}/redo-prompts/{pid}/takes",
            files=[
                ("files", ("take-3.png", PNG_A, "image/png")),
                ("files", ("take-4.png", PNG_B, "image/png")),
            ],
        ).json()["added"]
        check("uploading 2 images for for_take=3 assigns takes 3 and 4", [t["take"] for t in up2] == [3, 4])

        # Start recheck then simulate restart recovery
        started = client.post(f"/api/query-sessions/{s1['id']}/redo-prompts/{pid}/recheck")
        check("recheck starts for new unchecked takes 3 & 4", started.status_code == 202 and [t["check_status"] for t in started.json()["takes"]] == ["done", "waiting", "waiting"])
        recovered = redo_store.recover_interrupted_rechecks()
        check("restart recovery fails waiting takes with exact message", recovered == 2)
        after_restart = client.get(f"/api/query-sessions/{s1['id']}/redo-prompts").json()["items"][0]
        check("waiting takes became failed with restart message", all(t["check_status"] == "failed" and t["error"] == "Stopped by a restart. Check again." for t in after_restart["takes"][1:]))

        # Can recheck failed takes again
        retry = client.post(f"/api/query-sessions/{s1['id']}/redo-prompts/{pid}/recheck")
        check("failed takes can be rechecked again", retry.status_code == 202)
        query_redo.execute_recheck(pid)
        final_prompt = client.get(f"/api/query-sessions/{s1['id']}/redo-prompts").json()["items"][0]
        check("all 3 takes are now done", all(t["check_status"] == "done" for t in final_prompt["takes"]))

    redo_store.close()
    run_store.close()
    session_store.close()
    print("All redo-recheck checks passed.")


if __name__ == "__main__":
    main()
