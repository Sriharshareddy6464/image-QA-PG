"""End-to-end checks for SHEET-1: sheets upload, plan linking, run hints, redo prompts, and migration 0011.

All test sheets and images are generated in memory. If the private dataset folder exists,
a read-only verification pass checks the exact counts reported by Ash.
"""

from __future__ import annotations

import io
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from openpyxl import Workbook

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

TMP_DIR = Path(tempfile.mkdtemp(prefix="imgqa-sheet1-"))
TMP_DB = TMP_DIR / "test.db"
TMP_STORAGE = TMP_DIR / "query-sessions"
TMP_STORAGE.mkdir(parents=True, exist_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{TMP_DB.as_posix()}"
os.environ["QUERY_SESSION_DIR"] = str(TMP_STORAGE)
os.environ["JOB_QUEUE_MODE"] = "local"

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services import database, query_plan, query_redo, query_runs, query_sessions  # noqa: E402
from app.services.ingest.classifier import DIALOGUE_SHEET_MESSAGE  # noqa: E402


class Checker:
    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0

    def check(self, label: str, ok: bool, detail: str = "") -> None:
        tag = "PASS" if ok else "FAIL"
        suffix = f" — {detail}" if detail else ""
        print(f"{tag}  {label}{suffix}")
        if ok:
            self.passed += 1
        else:
            self.failed += 1


def make_png_bytes(color=(120, 80, 50), size=(64, 64)) -> bytes:
    img = np.zeros((size[1], size[0], 3), dtype=np.uint8)
    img[:] = color
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def workbook_bytes(headers: list[str], rows: list[list], sheet_name: str = "random note tab") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name
    ws.append(headers)
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def alembic_cfg() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{TMP_DB.as_posix()}")
    return cfg


def rebind_stores() -> None:
    url = f"sqlite:///{TMP_DB.as_posix()}"
    database.get_engine(url).dispose()
    query_sessions.store = query_sessions.QuerySessionStore(TMP_STORAGE, db_path=TMP_DB)
    query_runs.store = query_runs.QueryRunStore(db_path=TMP_DB)
    query_runs.session_store = query_sessions.store
    query_redo.store = query_redo.QueryRedoStore(TMP_STORAGE, db_path=TMP_DB)
    query_plan.store = query_plan.QueryPlanStore(db_path=TMP_DB)
    from app.routes import query_sessions as qs_route

    qs_route.store = query_sessions.store


def run_checks() -> int:
    c = Checker()
    cfg = alembic_cfg()
    command.upgrade(cfg, "0010_query_redo_recheck")
    rebind_stores()

    # Create a pre-existing session before migration 0011 to prove additive upgrade
    pre = query_sessions.store.create("Before 0011")
    command.upgrade(cfg, "0011_query_sheets_plan")
    rebind_stores()
    c.check("0011 preserves existing session", query_sessions.store.get(pre.id) is not None)

    # Downgrade and re-upgrade cleanly
    command.downgrade(cfg, "0010_query_redo_recheck")
    command.upgrade(cfg, "0011_query_sheets_plan")
    rebind_stores()
    c.check("0011 downgrades and upgrades cleanly", query_sessions.store.get(pre.id) is not None)

    client = TestClient(app)
    res = client.post("/api/query-sessions", json={"title": "Sheet test"})
    c.check("create session 201", res.status_code == 201)
    sid = res.json()["id"]

    # Upload 2 masters
    m1_bytes = make_png_bytes((20, 40, 200))
    m2_bytes = make_png_bytes((200, 40, 20))
    up_m = client.post(
        f"/api/query-sessions/{sid}/master-shots",
        files=[
            ("files", ("master_teacher.png", m1_bytes, "image/png")),
            ("files", ("master_students.png", m2_bytes, "image/png")),
        ],
    )
    c.check("upload 2 masters", up_m.status_code == 200 and len(up_m.json()["added"]) == 2)
    m1_id = up_m.json()["added"][0]["id"]
    m2_id = up_m.json()["added"][1]["id"]

    # Upload master + production (wrong column order + empty row + missing reuse + reuse-of-reuse) + dialogue
    master_xlsx = workbook_bytes(
        ["Char 1 URL", "Unified Master Prompt (16:9)", "S.No", "Char 2 URL", "Environment URL"],
        [
            [
                "https://example.invalid/c1.jpg",
                "There are exactly 2 distinct characters present. Character Seating (Exactly 2): Left: Maya: 23yo Female. Right: Arun: 14yo Male.",
                "Scene 1",
                "N/A",
                "https://example.invalid/env1.png",
            ],
            [
                "https://example.invalid/c2.jpg",
                "There are exactly 1 distinct characters present. Left: Sana: 13yo Female.",
                "Scene 2",
                "N/A",
                "N/A",
            ],
        ],
        sheet_name="proceed to next stage",
    )
    prod_xlsx = workbook_bytes(
        ["Vision-Analyzed Camera Prompt", "Script Characters", "Banked Ref", "Scene", "Dialogue / Audio", "Type", "Shot #", "Image Ref"],
        [
            ["Close-up Maya smiling", "Maya", "[NEW]", 1.0, "Hello everyone", "[Dialogue]", 1.0, "https://example.invalid/m1.png"],
            [None, None, None, None, None, None, None, None],  # empty row
            ["Insert notebook", "Visual Insert", "[NEW]", 1.0, "Notebook opens", "[Action]", 2.0, "N/A"],
            ["Reuse shot 1 framing", "Maya", "[REUSE SHOT #1]", 1.0, "Again Maya", "[Dialogue]", 3.0, "N/A"],
            ["Arun reaction", "Arun", "[NEW]", 1.0, "Looks surprised", "[Action]", 5.0, "N/A"],
            ["Bad reuse missing", "Sana", "[REUSE SHOT #99]", 2.0, "Missing target", "[Action]", 6.0, "N/A"],
            ["Bad reuse of reuse", "Maya", "[REUSE SHOT #3]", 1.0, "Chain reuse", "[Action]", 7.0, "N/A"],
            ["Sana close-up", "Sana", "[NEW]", 2.0, "Good point", "[Dialogue]", 15.0, "N/A"],
        ],
        sheet_name="fix outfit note",
    )
    dialogue_xlsx = workbook_bytes(
        ["serial_no", "scene_no", "scene_name", "character", "voice_id", "dialogue", "detected_language", "language_code"],
        [[1.0, 1.0, "INT. ROOM", "Maya", "v123", "Hello", "English", "en"]],
        sheet_name="proceed to next stage",
    )

    up_s = client.post(
        f"/api/query-sessions/{sid}/sheets",
        files=[
            ("files", ("totally_wrong_name_a.xlsx", master_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
            ("files", ("totally_wrong_name_b.xlsx", prod_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
            ("files", ("totally_wrong_name_c.xlsx", dialogue_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
        ],
    )
    body = up_s.json()
    c.check("POST /sheets returns 200", up_s.status_code == 200)
    c.check("added master & production by columns", [a["type"] for a in body["added"]] == ["master", "production"], str(body["added"]))
    c.check(
        "dialogue sheet rejected with exact message",
        len(body["rejected"]) == 1 and body["rejected"][0]["reason"] == DIALOGUE_SHEET_MESSAGE,
        str(body["rejected"]),
    )
    c.check(
        "session exposes master_sheet and shot_sheet",
        body["session"]["master_sheet"] is not None and body["session"]["shot_sheet"] is not None,
    )

    # Check GET /plan
    plan_res = client.get(f"/api/query-sessions/{sid}/plan")
    c.check("GET /plan returns 200", plan_res.status_code == 200)
    plan = plan_res.json()
    c.check(
        "master scenes parsed people & counts",
        len(plan["masters"]) == 2
        and plan["masters"][0]["people"] == ["Maya", "Arun"]
        and plan["masters"][0]["people_count"] == 2
        and plan["masters"][1]["people"] == ["Sana"]
        and plan["masters"][1]["people_count"] == 1,
        str(plan["masters"]),
    )
    c.check(
        "plan counts match (empty row skipped)",
        plan["counts"] == {"total": 7, "new": 4, "reuse": 3, "inserts": 1, "linked": 0, "missing": 4},
        str(plan["counts"]),
    )
    prob_texts = [p["text"] for p in plan["problems"]]
    c.check(
        "reuse of missing shot reported as problem",
        any("99" in t for t in prob_texts),
        str(prob_texts),
    )
    c.check(
        "reuse of reused shot reported as problem",
        any("itself a reuse" in t for t in prob_texts),
        str(prob_texts),
    )

    # Upload production shots to test exact suggestion matching (Scene1_Arun_005 should suggest Shot 5, NOT Shot 1; Shot 15 must NOT match 5)
    up_sh = client.post(
        f"/api/query-sessions/{sid}/shots",
        files=[
            ("files", ("Scene1_Arun_005.png", make_png_bytes((50, 120, 50)), "image/png")),
            ("files", ("Scene1_Maya_15.png", make_png_bytes((150, 120, 50)), "image/png")),
            ("files", ("Scene1_Maya_001.png", make_png_bytes((80, 80, 80)), "image/png")),
            ("files", ("insert_notebook.png", make_png_bytes((90, 90, 90)), "image/png")),
            ("files", ("extra_unlisted.png", make_png_bytes((100, 100, 100)), "image/png")),
        ],
    )
    shots_added = {f["name"]: f["id"] for f in up_sh.json()["added"]}
    c.check("upload 5 shot images", up_sh.status_code == 200 and len(shots_added) == 5)

    plan2 = client.get(f"/api/query-sessions/{sid}/plan").json()
    by_num = {s["number"]: s for s in plan2["shots"]}
    c.check(
        "suggests Shot 5 for Scene1_Arun_005.png only, never auto-linked",
        by_num[5]["suggested_file_id"] == shots_added["Scene1_Arun_005.png"] and by_num[5]["file_id"] is None,
    )
    c.check(
        "suggests Shot 1 for Scene1_Maya_001.png, not Scene1_Maya_15.png",
        by_num[1]["suggested_file_id"] == shots_added["Scene1_Maya_001.png"],
    )
    c.check(
        "Visual Insert shot has no suggestion",
        by_num[2]["suggested_file_id"] is None and by_num[2]["is_insert"] is True,
    )

    # Link Scene 1 -> m1, Scene 2 -> m2
    p_sc = client.patch(f"/api/query-sessions/{sid}/plan/scenes/1", json={"master_id": m1_id})
    c.check("PATCH /plan/scenes/1 links m1", p_sc.status_code == 200 and p_sc.json()["masters"][0]["master_id"] == m1_id)
    p_sc_bad = client.patch(f"/api/query-sessions/{sid}/plan/scenes/1", json={"master_id": "missing"})
    c.check("PATCH /plan/scenes/1 rejects bad master", p_sc_bad.status_code == 422)

    # Link Shot 1, Shot 2 (insert), Shot 5
    l1 = client.patch(f"/api/query-sessions/{sid}/plan/shots/1", json={"file_id": shots_added["Scene1_Maya_001.png"]})
    c.check("PATCH /plan/shots/1 links Maya shot", l1.status_code == 200)
    # Reused Shot 3 should show Shot 1's image and reject its own link
    by_num3 = {s["number"]: s for s in l1.json()["shots"]}
    c.check("reused Shot 3 displays source Shot 1 image", by_num3[3]["file_id"] == shots_added["Scene1_Maya_001.png"])
    l3 = client.patch(f"/api/query-sessions/{sid}/plan/shots/3", json={"file_id": shots_added["extra_unlisted.png"]})
    c.check("reused Shot 3 rejects direct link (422)", l3.status_code == 422)
    # Duplicate link rejected
    l_dup = client.patch(f"/api/query-sessions/{sid}/plan/shots/5", json={"file_id": shots_added["Scene1_Maya_001.png"]})
    c.check("one image cannot link to two shots (422)", l_dup.status_code == 422)

    client.patch(f"/api/query-sessions/{sid}/plan/shots/2", json={"file_id": shots_added["insert_notebook.png"]})
    client.patch(f"/api/query-sessions/{sid}/plan/shots/5", json={"file_id": shots_added["Scene1_Arun_005.png"]})

    # Verify replacement of production sheet keeps valid links
    prod_csv = (
        "Shot #,Scene,Type,Banked Ref,Script Characters,Dialogue / Audio,Vision-Analyzed Camera Prompt\n"
        "1,1,[Dialogue],[NEW],Maya,Hello everyone,Close-up Maya smiling\n"
        "2,1,[Action],[NEW],Visual Insert,Notebook opens,Insert notebook\n"
        "5,1,[Action],[NEW],Arun,Looks surprised,Arun reaction prompt\n"
        "3,1,[Dialogue],[REUSE SHOT #1],Maya,Again Maya,Reuse shot 1\n"
    ).encode("utf-8")
    up_csv = client.post(
        f"/api/query-sessions/{sid}/sheets",
        files=[("files", ("shots_v2.csv", prod_csv, "text/csv"))],
    )
    c.check("CSV version of production sheet accepted", up_csv.status_code == 200 and up_csv.json()["added"][0]["type"] == "production")
    plan_csv = client.get(f"/api/query-sessions/{sid}/plan").json()
    by_num_csv = {s["number"]: s for s in plan_csv["shots"]}
    c.check("replacing production sheet preserves links", by_num_csv[5]["file_id"] == shots_added["Scene1_Arun_005.png"])
    c.check("CSV counts accurate", plan_csv["counts"] == {"total": 4, "new": 3, "reuse": 1, "inserts": 1, "linked": 3, "missing": 0}, str(plan_csv["counts"]))

    # Run check with stubbed detector: sorter says m2 (disagrees with sheet m1!), 3 people detected on Shot 5
    def fake_inspect(data, image_id, master_features):
        if image_id == shots_added["Scene1_Arun_005.png"]:
            return {
                "status": "done",
                "detector_unavailable": False,
                "error": None,
                "width": 64,
                "height": 64,
                "detections": [
                    {"label": "person", "score": 0.9, "box": [0.1, 0.1, 0.2, 0.5]},
                    {"label": "person", "score": 0.85, "box": [0.4, 0.1, 0.2, 0.5]},
                    {"label": "person", "score": 0.8, "box": [0.7, 0.1, 0.2, 0.5]},
                ],
                "master_id": m2_id,
                "sort_status": "sorted",
                "sort_reason": None,
            }
        return {
            "status": "done",
            "detector_unavailable": False,
            "error": None,
            "width": 64,
            "height": 64,
            "detections": [{"label": "book", "score": 0.7, "box": [0.2, 0.2, 0.3, 0.3]}],
            "master_id": m1_id,
            "sort_status": "sorted",
            "sort_reason": None,
        }

    run_rec = query_runs.store.create(sid, "sheet check")
    with (
        patch.object(query_runs.detector, "readiness", return_value={"ready": True}),
        patch.object(query_runs, "prepare_session_master_features", return_value={}),
        patch.object(query_runs, "inspect_image_bytes", side_effect=fake_inspect),
    ):
        query_runs.execute_run(run_rec.id)

    run_json = client.get(f"/api/query-sessions/{sid}/runs/latest").json()
    res_by_file = {r["file_id"]: r for r in run_json["results"]}
    r5 = res_by_file[shots_added["Scene1_Arun_005.png"]]
    r2 = res_by_file[shots_added["insert_notebook.png"]]
    c.check("sheet master wins over sorter", r5["master_id"] == m1_id and r5["master_source"] == "sheet", str(r5))
    c.check("sorter disagreement returned as hint", r5["sorter_hint"] == {"master_id": m2_id, "status": "sorted"}, str(r5["sorter_hint"]))
    c.check("expected count and people_found set without setting verdict", r5["expected"] == {"people": ["Arun"], "count": 1} and r5["people_found"] == 3 and r5["verdict"] is None, str(r5))
    c.check("insert shot has expected.count null", r2["expected"] == {"people": [], "count": None}, str(r2["expected"]))

    # User pick overrides sheet, clearing returns to sheet
    p_user = client.patch(f"/api/query-sessions/{sid}/runs/latest/results/{shots_added['Scene1_Arun_005.png']}", json={"master_id": m2_id, "verdict": "wrong", "reason": "Too many people"})
    r5_u = {r["file_id"]: r for r in p_user.json()["results"]}[shots_added["Scene1_Arun_005.png"]]
    c.check("user pick overrides sheet master", r5_u["master_id"] == m2_id and r5_u["master_source"] == "user")
    p_clear = client.patch(f"/api/query-sessions/{sid}/runs/latest/results/{shots_added['Scene1_Arun_005.png']}", json={"master_id": None})
    r5_c = {r["file_id"]: r for r in p_clear.json()["results"]}[shots_added["Scene1_Arun_005.png"]]
    c.check("clearing user master falls back to sheet master", r5_c["master_id"] == m1_id and r5_c["master_source"] == "sheet")

    # Redo prompt contains Issue before Original prompt: camera_prompt
    redo_res = client.post(
        f"/api/query-sessions/{sid}/redo-prompts",
        json={"mode": "individual", "file_ids": [shots_added["Scene1_Arun_005.png"]], "instruction": "Only Arun"},
    )
    c.check("create redo prompt 201", redo_res.status_code == 201)
    ptext = redo_res.json()["items"][0]["text"]
    c.check(
        "redo prompt puts Issue before Original prompt with camera_prompt",
        "Issue: Too many people" in ptext
        and "Original prompt:\nArun reaction prompt" in ptext
        and ptext.index("Issue: Too many people") < ptext.index("Original prompt:"),
        ptext,
    )

    # FIX 3: PUT /shot-sheet rejects dialogue/master sheets with 415 keeping old file & plan;
    # non-parseable accepted files (e.g. md or unparseable xlsx) replace file and clear old production plan.
    prev_sheet_id = client.get(f"/api/query-sessions/{sid}").json()["shot_sheet"]["id"]
    put_dlg = client.put(
        f"/api/query-sessions/{sid}/shot-sheet",
        files={"file": ("audio.xlsx", dialogue_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    c.check(
        "PUT /shot-sheet rejects dialogue sheet with 415",
        put_dlg.status_code == 415 and put_dlg.json().get("detail") == DIALOGUE_SHEET_MESSAGE,
        str(put_dlg.text),
    )
    c.check(
        "PUT /shot-sheet dialogue rejection keeps old file and plan",
        client.get(f"/api/query-sessions/{sid}").json()["shot_sheet"]["id"] == prev_sheet_id
        and len(client.get(f"/api/query-sessions/{sid}/plan").json()["shots"]) == 4,
    )
    put_mst = client.put(
        f"/api/query-sessions/{sid}/shot-sheet",
        files={"file": ("master.xlsx", master_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    c.check(
        "PUT /shot-sheet rejects master sheet with 415",
        put_mst.status_code == 415 and "master" in put_mst.json().get("detail", "").lower(),
        str(put_mst.text),
    )
    c.check(
        "PUT /shot-sheet master rejection keeps old file and plan",
        client.get(f"/api/query-sessions/{sid}").json()["shot_sheet"]["id"] == prev_sheet_id
        and len(client.get(f"/api/query-sessions/{sid}/plan").json()["shots"]) == 4,
    )
    put_bad_xlsx = client.put(
        f"/api/query-sessions/{sid}/shot-sheet",
        files={"file": ("notes.xlsx", b"not a valid workbook", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    c.check("PUT /shot-sheet accepts unparseable xlsx and clears old production plan", put_bad_xlsx.status_code == 200 and len(client.get(f"/api/query-sessions/{sid}/plan").json()["shots"]) == 0)

    # Restore valid CSV production sheet, then verify PUT with txt clears plan too.
    client.put(f"/api/query-sessions/{sid}/shot-sheet", files={"file": ("shots_v3.csv", prod_csv, "text/csv")})
    c.check("PUT /shot-sheet valid CSV populates plan", len(client.get(f"/api/query-sessions/{sid}/plan").json()["shots"]) == 4)
    put_txt = client.put(f"/api/query-sessions/{sid}/shot-sheet", files={"file": ("notes.txt", b"plain notes", "text/plain")})
    c.check("PUT /shot-sheet txt replaces file and clears old production plan", put_txt.status_code == 200 and put_txt.json()["shot_sheet"]["name"] == "notes.txt" and len(client.get(f"/api/query-sessions/{sid}/plan").json()["shots"]) == 0)

    # Deleting production sheet clears shots plan
    sheet_id = client.get(f"/api/query-sessions/{sid}").json()["shot_sheet"]["id"]
    del_res = client.delete(f"/api/query-sessions/{sid}/files/{sheet_id}")
    c.check("delete production sheet 200", del_res.status_code == 200)
    plan_after_del = client.get(f"/api/query-sessions/{sid}/plan").json()
    c.check("deleting production sheet clears plan shots", len(plan_after_del["shots"]) == 0)

    # Optional read-only check on real dataset sheets
    real_dir = Path(r"C:\Users\Sriharsha\Clients\fastpace\img-qa\dataset\testing files\shotdivision sheets")
    if real_dir.is_dir():
        ms = query_plan.parse_query_sheet_bytes("MasterShot.xlsx", (real_dir / "MasterShot.xlsx").read_bytes())
        ps = query_plan.parse_query_sheet_bytes("Production Shots.xlsx", (real_dir / "Production Shots.xlsx").read_bytes())
        shots = ps["shots"]
        c.check("real MasterShot: Scene 1 = 6 people, Scene 2 = 5 people", ms["scenes"][0]["people_count"] == 6 and len(ms["scenes"][0]["people"]) == 6 and ms["scenes"][1]["people_count"] == 5 and len(ms["scenes"][1]["people"]) == 5)
        c.check("real Production Shots: 66 total (53 s1, 13 s2)", len(shots) == 66 and sum(1 for s in shots if s["scene"] == 1) == 53 and sum(1 for s in shots if s["scene"] == 2) == 13)
        c.check("real Production Shots: 25 new, 41 reuse, 13 inserts", sum(1 for s in shots if s["reuse_of"] is None) == 25 and sum(1 for s in shots if s["reuse_of"] is not None) == 41 and sum(1 for s in shots if s["reuse_of"] is None and s["is_insert"]) == 13)
        try:
            query_plan.parse_query_sheet_bytes("Audios.xlsx", (real_dir / "Audios.xlsx").read_bytes())
            c.check("real Audios.xlsx rejected", False)
        except query_plan.DialogueSheetError as exc:
            c.check("real Audios.xlsx rejected with exact message", str(exc) == DIALOGUE_SHEET_MESSAGE)

    print(f"\n{c.passed} passed, {c.failed} failed.")
    return 1 if c.failed else 0


if __name__ == "__main__":
    raise SystemExit(run_checks())
