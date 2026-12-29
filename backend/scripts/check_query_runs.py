"""Temporary-SQLite contract, progress, restart and race checks for QRY-3.

Run from backend: python scripts/check_query_runs.py
Run the optional read-only model timing pass with --real-dataset.
"""

import concurrent.futures
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
TEST_ROOT = Path(tempfile.mkdtemp(prefix="imgqa-query-runs-"))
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

PNG = cv2.imencode(".png", np.zeros((64, 64, 3), dtype=np.uint8))[1].tobytes()


def check(label: str, condition: bool) -> None:
    print(f"{'PASS' if condition else 'FAIL'}  {label}", flush=True)
    if not condition:
        raise SystemExit(1)


def upload_shots(client: TestClient, session_id: str, count: int = 1):
    return client.post(
        f"/api/query-sessions/{session_id}/shots",
        files=[("files", (f"shot-{index}.png", PNG, "image/png")) for index in range(count)],
    )


def _install_fake_detector(*, entered=None, release=None):
    calls = 0
    lock = threading.Lock()

    def prepare(data, **_kwargs):
        if data != PNG:
            return SimpleNamespace(status="failed", error="Image bytes could not be decoded.", image=None, geometry=None)
        return SimpleNamespace(status="ok", error=None, image=np.zeros((20, 30, 3), dtype=np.uint8), geometry=lambda: {"width": 30, "height": 20})

    def detect(image, *, geometry=None):
        nonlocal calls
        with lock:
            calls += 1
            current = calls
        if current == 1 and entered is not None:
            entered.set()
            release.wait(timeout=10)
        return {
            "status": "ok",
            "detections": [
                {"class": "person", "confidence": 0.91, "bbox_normalized": {"x_min": -0.2, "y_min": 0.25, "x_max": 1.3, "y_max": 1.2}},
            ],
        }

    query_runs.preprocess.prepare = prepare
    query_runs.detector.readiness = lambda: {"ready": True, "status": "ready"}
    query_runs.detector.detect = detect


def main() -> None:
    root = TEST_ROOT
    original_database_url = os.environ.get("DATABASE_URL")
    original_session_dir = os.environ.get("QUERY_SESSION_DIR")
    fallback_dir = root / "fallback-files"
    os.environ["DATABASE_URL"] = ""
    os.environ["QUERY_SESSION_DIR"] = str(fallback_dir)
    fallback_session_store = QuerySessionStore(fallback_dir)
    fallback_run_store = QueryRunStore()
    check("query runs and query sessions share the folder-derived database", fallback_run_store._url == fallback_session_store._url)
    fallback_run_store.close()
    fallback_session_store.close()
    if original_database_url is None:
        os.environ.pop("DATABASE_URL", None)
    else:
        os.environ["DATABASE_URL"] = original_database_url
    if original_session_dir is None:
        os.environ.pop("QUERY_SESSION_DIR", None)
    else:
        os.environ["QUERY_SESSION_DIR"] = original_session_dir
    session_store = QuerySessionStore(root / "files", db_path=root / "query.db")
    run_store = QueryRunStore(db_path=root / "query.db")
    session_routes.store = session_store
    query_runs.store = run_store
    query_runs.session_store = session_store
    enqueued: list[str] = []
    run_routes.queue.enqueue = lambda job_id: enqueued.append(job_id) or "local"
    client = TestClient(app)
    client.__enter__()

    empty = client.post("/api/query-sessions", json={}).json()
    no_shots = client.post(f"/api/query-sessions/{empty['id']}/runs", json={})
    check("run start rejects sessions without shots with 409", no_shots.status_code == 409 and isinstance(no_shots.json().get("detail"), str))
    missing = client.get(f"/api/query-sessions/{empty['id']}/runs/latest")
    check("latest run returns 404 when no run exists", missing.status_code == 404)

    session = client.post("/api/query-sessions", json={"title": "Progress"}).json()
    uploaded = upload_shots(client, session["id"], 2).json()["added"]
    started = client.post(f"/api/query-sessions/{session['id']}/runs", json={"note": "  manual note  "})
    run_payload = started.json()
    check("POST run returns 202 with exact queued run contract", started.status_code == 202 and set(run_payload) == {"id", "session_id", "note", "status", "total", "done", "error", "created_at", "finished_at", "results"} and run_payload["status"] == "queued" and run_payload["note"] == "  manual note  " and run_payload["total"] == 2 and run_payload["done"] == 0)
    check("initial results are waiting in upload order with null matching fields", [item["file_id"] for item in run_payload["results"]] == [item["id"] for item in uploaded] and all(item["status"] == "waiting" and item["master_id"] is None and item["sort_status"] is None and item["not_detected"] is None and item["verdict"] is None and item["reason"] is None for item in run_payload["results"]))
    check("run note over 2000 characters is rejected", client.post(f"/api/query-sessions/{session['id']}/runs", json={"note": "x" * 2001}).status_code == 422)
    check("active run rejects a second start with 409", client.post(f"/api/query-sessions/{session['id']}/runs", json={}).status_code == 409)

    entered, release = threading.Event(), threading.Event()
    _install_fake_detector(entered=entered, release=release)
    run_id = run_payload["id"]
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        worker = executor.submit(query_runs.execute_run, run_id)
        check("worker reaches detection off the request thread", entered.wait(timeout=5))
        progress = client.get(f"/api/query-sessions/{session['id']}/runs/latest").json()
        check("API serves progress while detector is blocked", progress["status"] == "running" and progress["total"] == 2 and progress["done"] == 0)
        release.set()
        worker.result(timeout=10)
    completed = client.get(f"/api/query-sessions/{session['id']}/runs/latest").json()
    check("run completes with upload-ordered detections", completed["status"] == "done" and completed["done"] == 2 and [item["file_id"] for item in completed["results"]] == [item["id"] for item in uploaded])
    result = completed["results"][0]
    check("result has exact fields and clamps normalized xywh box", set(result) == {"file_id", "status", "error", "width", "height", "detections", "master_id", "sort_status", "sort_reason", "master_source", "sorter_hint", "expected", "people_found", "not_detected", "verdict", "reason"} and result["status"] == "done" and result["width"] == 30 and result["height"] == 20 and result["detections"][0]["box"] == [0.0, 0.25, 1.0, 0.75] and 0 <= result["detections"][0]["score"] <= 1)
    check("runs without master shots leave master, sort status, sort reason and reason null", all(item["master_id"] is None and item["sort_status"] is None and item["sort_reason"] is None and item["reason"] is None for item in completed["results"]))

    sorted_session = client.post("/api/query-sessions", json={}).json()
    client.post(f"/api/query-sessions/{sorted_session['id']}/master-shots", files={"files": ("master.png", PNG, "image/png")})
    sorted_shots = upload_shots(client, sorted_session["id"], 2).json()["added"]
    sorted_run = client.post(f"/api/query-sessions/{sorted_session['id']}/runs", json={}).json()
    _install_fake_detector()
    query_runs.execute_run(sorted_run["id"])
    sorted_result = client.get(f"/api/query-sessions/{sorted_session['id']}/runs/latest").json()
    check("each shot is sorted to its master and sort_reason stays separate from user reason", sorted_result["status"] == "done" and [item["file_id"] for item in sorted_result["results"]] == [item["id"] for item in sorted_shots] and all(item["master_id"] == client.get(f"/api/query-sessions/{sorted_session['id']}").json()["master_shots"][0]["id"] and item["sort_status"] == "sorted" and item["sort_reason"] == "background_lab_top_and_margin_clear" and item["reason"] is None for item in sorted_result["results"]))

    racing = client.post("/api/query-sessions", json={}).json()
    upload_shots(client, racing["id"])

    def start_race():
        return client.post(f"/api/query-sessions/{racing['id']}/runs", json={}).status_code

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        race_statuses = sorted(executor.map(lambda _index: start_race(), range(2)))
    check("two simultaneous starts produce one 202 and one 409", race_statuses == [202, 409])

    mixed = client.post("/api/query-sessions", json={}).json()
    upload_shots(client, mixed["id"])
    session_store.add_file(mixed["id"], name="broken.png", kind="shot", ext=".png", mime_type="image/png", data=b"not an image")
    mixed_run = client.post(f"/api/query-sessions/{mixed['id']}/runs", json={}).json()
    _install_fake_detector()
    query_runs.execute_run(mixed_run["id"])
    mixed_result = client.get(f"/api/query-sessions/{mixed['id']}/runs/latest").json()
    check("one bad image fails only its own result", mixed_result["status"] == "done" and [item["status"] for item in mixed_result["results"]] == ["done", "failed"] and "could not be decoded" in mixed_result["results"][1]["error"])

    unavailable = client.post("/api/query-sessions", json={}).json()
    upload_shots(client, unavailable["id"])
    unavailable_run = client.post(f"/api/query-sessions/{unavailable['id']}/runs", json={}).json()
    query_runs.detector.readiness = lambda: {"ready": False, "status": "unavailable", "error": "Pinned YOLOX model is missing."}
    query_runs.execute_run(unavailable_run["id"])
    unavailable_result = client.get(f"/api/query-sessions/{unavailable['id']}/runs/latest").json()
    check("missing detector fails the run with a clear reason", unavailable_result["status"] == "failed" and "YOLOX" in unavailable_result["error"] and unavailable_result["results"][0]["status"] == "failed")

    deleted_shot = client.post("/api/query-sessions", json={}).json()
    deleted_shot_file = upload_shots(client, deleted_shot["id"]).json()["added"][0]["id"]
    deleted_shot_run = client.post(f"/api/query-sessions/{deleted_shot['id']}/runs", json={}).json()
    session_store.remove_file(deleted_shot["id"], deleted_shot_file)
    _install_fake_detector()
    query_runs.execute_run(deleted_shot_run["id"])
    deleted_shot_result = client.get(f"/api/query-sessions/{deleted_shot['id']}/runs/latest").json()
    check("deleting a shot during a run removes its active result and keeps the run consistent", deleted_shot_result["status"] == "done" and deleted_shot_result["total"] == 0 and deleted_shot_result["done"] == 0 and deleted_shot_result["results"] == [])

    deleted_session = client.post("/api/query-sessions", json={}).json()
    upload_shots(client, deleted_session["id"])
    deleted_session_run = client.post(f"/api/query-sessions/{deleted_session['id']}/runs", json={}).json()
    session_store.delete(deleted_session["id"])
    query_runs.execute_run(deleted_session_run["id"])
    check("deleting a session during a run cascades run and result rows safely", run_store.get(deleted_session_run["id"]) is None and client.get(f"/api/query-sessions/{deleted_session['id']}/runs/latest").status_code == 404)

    restart = client.post("/api/query-sessions", json={}).json()
    upload_shots(client, restart["id"])
    restart_run = client.post(f"/api/query-sessions/{restart['id']}/runs", json={}).json()
    client.__exit__(None, None, None)
    client = TestClient(app)
    client.__enter__()
    recovered = client.get(f"/api/query-sessions/{restart['id']}/runs/latest").json()
    retry = client.post(f"/api/query-sessions/{restart['id']}/runs", json={})
    check("app restart fails interrupted runs with the required message and allows retry", recovered["status"] == "failed" and recovered["error"] == "Stopped by a restart. Start the check again." and retry.status_code == 202)

    migration_db = root / "migration.db"
    config = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parent.parent / "alembic"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{migration_db.as_posix()}")
    command.upgrade(config, "0004_query_sessions")
    legacy_engine = get_engine(f"sqlite:///{migration_db.as_posix()}")
    with legacy_engine.begin() as connection:
        connection.execute(text("INSERT INTO query_sessions (id, title, created_at, updated_at) VALUES ('legacy', 'legacy', 'now', 'now')"))
    command.upgrade(config, "head")
    check("QRY-3 migration upgrades additively and preserves QRY-2 data", "query_runs" in inspect(legacy_engine).get_table_names() and "query_sessions" in inspect(legacy_engine).get_table_names())
    command.downgrade(config, "0004_query_sessions")
    check("QRY-3 migration downgrades only its run tables", "query_runs" not in inspect(legacy_engine).get_table_names() and "query_sessions" in inspect(legacy_engine).get_table_names())
    command.upgrade(config, "head")
    check("QRY-3 migration can upgrade again after downgrade", "query_runs" in inspect(legacy_engine).get_table_names())

    client.__exit__(None, None, None)
    print("All query-run checks passed.")


def real_dataset_check() -> None:
    from app.services.cv import detector, preprocess

    fixture_dir = Path(__file__).resolve().parent / "fixtures" / "detection"
    images = sorted(fixture_dir.glob("*.jpg"))[:5]
    if len(images) < 5:
        raise SystemExit(f"Expected five read-only detection fixtures in {fixture_dir}.")
    readiness = detector.readiness()
    if not readiness.get("ready"):
        raise SystemExit(f"YOLOX detector unavailable: {readiness.get('error')}")
    for path in images:
        started = time.perf_counter()
        prepared = preprocess.prepare(path.read_bytes(), max_bytes=25 * 1024 * 1024)
        if prepared.status != "ok":
            raise SystemExit(f"{path.name}: image decode failed: {prepared.error}")
        result = detector.detect(prepared.image, geometry=prepared.geometry())
        elapsed_ms = (time.perf_counter() - started) * 1000
        if result.get("status") != "ok":
            raise SystemExit(f"{path.name}: YOLOX run failed: {result.get('error')}")
        print(f"PASS real YOLOX {path.name}: {len(result.get('detections') or [])} detections, {elapsed_ms:.2f} ms", flush=True)


if __name__ == "__main__":
    if "--real-dataset" in sys.argv[1:]:
        real_dataset_check()
    else:
        main()
