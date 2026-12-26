"""Temporary-SQLite checks for QRY-5 Parts A & B (sort_reason + user decisions).

Run from backend: python scripts/check_query_results.py
"""

import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
TEST_ROOT = Path(tempfile.mkdtemp(prefix="imgqa-query-results-"))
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
from app.routes import query_runs as run_routes  # noqa: E402
from app.routes import query_sessions as session_routes  # noqa: E402
from app.services import query_runs  # noqa: E402
from app.services.database import get_engine  # noqa: E402
from app.services.query_runs import QueryRunStore  # noqa: E402
from app.services.query_sessions import QuerySessionStore  # noqa: E402

PNG_A = cv2.imencode(".png", np.full((64, 64, 3), 40, dtype=np.uint8))[1].tobytes()
PNG_B = cv2.imencode(".png", np.full((64, 64, 3), 180, dtype=np.uint8))[1].tobytes()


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
    query_runs.detector.detect = lambda image, *, geometry=None: {
        "status": "ok",
        "detections": [],
    }


def test_migrations(root: Path) -> None:
    db_path = root / "mig_results.db"
    config = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parent.parent / "alembic"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")

    command.upgrade(config, "0006_query_run_sorting")
    engine = get_engine(f"sqlite:///{db_path.as_posix()}")
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO query_sessions (id, title, created_at, updated_at) VALUES ('s1', 'S1', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"))
        conn.execute(text("INSERT INTO query_runs (id, session_id, status, total, done, created_at) VALUES ('r1', 's1', 'done', 1, 1, '2026-01-01T00:00:00+00:00')"))
        conn.execute(text("INSERT INTO query_run_results (run_id, file_id, status, detections_json, master_id, sort_status, reason) VALUES ('r1', 'f1', 'done', '[]', 'm1', 'sorted', 'background_lab_top_and_margin_clear')"))

    command.upgrade(config, "0007_query_sort_reason")
    with engine.connect() as conn:
        row = conn.execute(text("SELECT sort_reason, reason FROM query_run_results WHERE file_id='f1'")).fetchone()
    check("0007 moves sorter code to sort_reason and clears reason", row == ("background_lab_top_and_margin_clear", None))

    command.upgrade(config, "0008_query_user_decisions")
    with engine.connect() as conn:
        row = conn.execute(text("SELECT auto_master_id, auto_sort_status, user_master_id, verdict FROM query_run_results WHERE file_id='f1'")).fetchone()
    check("0008 copies existing master/sort_status into auto columns", row == ("m1", "sorted", None, None))

    command.downgrade(config, "0007_query_sort_reason")
    cols_0007 = {c["name"] for c in inspect(engine).get_columns("query_run_results")}
    check("0008 downgrades cleanly without removing sort_reason", "verdict" not in cols_0007 and "sort_reason" in cols_0007)

    command.downgrade(config, "0006_query_run_sorting")
    with engine.connect() as conn:
        row = conn.execute(text("SELECT reason FROM query_run_results WHERE file_id='f1'")).fetchone()
    check("0007 downgrade restores sorter code to reason", row == ("background_lab_top_and_margin_clear",))

    command.upgrade(config, "head")
    engine.dispose()


def main() -> None:
    test_migrations(TEST_ROOT)

    session_store = QuerySessionStore(TEST_ROOT / "files", db_path=TEST_ROOT / "results.db")
    run_store = QueryRunStore(db_path=TEST_ROOT / "results.db")
    session_routes.store = session_store
    query_runs.store = run_store
    query_runs.session_store = session_store
    run_routes.queue.enqueue = lambda _job_id: "local"

    install_fake_detector()

    with TestClient(app) as client:
        s1 = client.post("/api/query-sessions", json={"title": "Decisions"}).json()
        s2 = client.post("/api/query-sessions", json={"title": "Other"}).json()

        masters = client.post(
            f"/api/query-sessions/{s1['id']}/master-shots",
            files=[
                ("files", ("master-a.png", PNG_A, "image/png")),
                ("files", ("master-b.png", PNG_B, "image/png")),
            ],
        ).json()["added"]
        other_master = client.post(
            f"/api/query-sessions/{s2['id']}/master-shots",
            files=[("files", ("other.png", PNG_A, "image/png"))],
        ).json()["added"][0]
        shot = client.post(
            f"/api/query-sessions/{s1['id']}/shots",
            files=[("files", ("shot-1.png", PNG_A, "image/png"))],
        ).json()["added"][0]

        run1 = client.post(f"/api/query-sessions/{s1['id']}/runs", json={}).json()
        # 409 while run active
        active_patch = client.patch(
            f"/api/query-sessions/{s1['id']}/runs/latest/results/{shot['id']}",
            json={"verdict": "correct"},
        )
        check("PATCH returns 409 while run is active", active_patch.status_code == 409)

        query_runs.execute_run(run1["id"])
        after1 = client.get(f"/api/query-sessions/{s1['id']}/runs/latest").json()["results"][0]
        check("sorter code goes to sort_reason, user reason stays null", after1["sort_reason"] is not None and after1["reason"] is None and after1["not_detected"] is None)

        auto_master = after1["master_id"]
        auto_sort_status = after1["sort_status"]
        other_s1_master = masters[1]["id"] if auto_master == masters[0]["id"] else masters[0]["id"]

        # 404 unknown shot / unknown session
        check("PATCH unknown shot returns 404", client.patch(f"/api/query-sessions/{s1['id']}/runs/latest/results/missing", json={"verdict": "wrong"}).status_code == 404)
        check("PATCH unknown session returns 404", client.patch(f"/api/query-sessions/nope/runs/latest/results/{shot['id']}", json={"verdict": "wrong"}).status_code == 404)

        # 422 bad values
        check("PATCH invalid verdict returns 422", client.patch(f"/api/query-sessions/{s1['id']}/runs/latest/results/{shot['id']}", json={"verdict": "maybe"}).status_code == 422)
        check("PATCH reason over 1000 chars returns 422", client.patch(f"/api/query-sessions/{s1['id']}/runs/latest/results/{shot['id']}", json={"reason": "x" * 1001}).status_code == 422)
        check("PATCH cross-session master returns 422", client.patch(f"/api/query-sessions/{s1['id']}/runs/latest/results/{shot['id']}", json={"master_id": other_master["id"]}).status_code == 422)

        # Set verdict, reason, master_id
        patched = client.patch(
            f"/api/query-sessions/{s1['id']}/runs/latest/results/{shot['id']}",
            json={"verdict": "redo", "reason": "Wardrobe jacket missing", "master_id": other_s1_master},
        )
        check("PATCH sets verdict, reason and user master", patched.status_code == 200 and patched.json()["results"][0]["verdict"] == "redo" and patched.json()["results"][0]["reason"] == "Wardrobe jacket missing" and patched.json()["results"][0]["master_id"] == other_s1_master and patched.json()["results"][0]["sort_status"] == "sorted")

        # Start a new run and execute -> user decisions carry over!
        run2 = client.post(f"/api/query-sessions/{s1['id']}/runs", json={}).json()
        query_runs.execute_run(run2["id"])
        after2 = client.get(f"/api/query-sessions/{s1['id']}/runs/latest").json()["results"][0]
        check("new run preserves user verdict, reason, and master override", after2["verdict"] == "redo" and after2["reason"] == "Wardrobe jacket missing" and after2["master_id"] == other_s1_master and after2["sort_status"] == "sorted")

        # Clearing master_id restores sorter's own answer
        restored = client.patch(
            f"/api/query-sessions/{s1['id']}/runs/latest/results/{shot['id']}",
            json={"master_id": None},
        ).json()["results"][0]
        check("master_id null restores sorter auto answer", restored["master_id"] == auto_master and restored["sort_status"] == auto_sort_status and restored["verdict"] == "redo")

        # Clearing verdict leaves reason intact
        cleared_v = client.patch(
            f"/api/query-sessions/{s1['id']}/runs/latest/results/{shot['id']}",
            json={"verdict": None},
        ).json()["results"][0]
        check("verdict null clears only verdict", cleared_v["verdict"] is None and cleared_v["reason"] == "Wardrobe jacket missing")

    run_store.close()
    session_store.close()
    print("All query-results checks passed.")


if __name__ == "__main__":
    main()
