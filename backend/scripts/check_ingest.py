"""Checks for deterministic document parsing and project ingestion.

All input files are generated in memory; no network calls are made.

Run:
    backend/.venv/Scripts/python.exe backend/scripts/check_ingest.py
"""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from openpyxl import Workbook  # noqa: E402

from app.services import document_intelligence as docs  # noqa: E402
from app.services.ingest import build_project, classify_file  # noqa: E402


class Checker:
    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0

    def check(self, label: str, condition: bool, detail: str = "") -> None:
        status = "PASS" if condition else "FAIL"
        text = f"{status}  {label}{(' - ' + detail) if detail else ''}"
        print(text.encode("ascii", "backslashreplace").decode("ascii"))
        if condition:
            self.passed += 1
        else:
            self.failed += 1


def check_headings(c: Checker) -> None:
    cases = [
        ("1. INT. MARKET - DAY", 1, "MARKET", "DAY"),
        ("SCENE 1 - INT. MARKET - DAY", 1, "MARKET", "DAY"),
        ("INT/EXT. CAR - NIGHT", None, "CAR", "NIGHT"),
        ("INT. MARKET - DAY", None, "MARKET", "DAY"),
    ]
    for line, own_number, location, time in cases:
        text = f"{line}\n\nMAYA walks through the door.\n"
        scenes = docs.parse_screenplay(text, asset_id="a1", filename="script.txt")
        ok = len(scenes) == 1
        if ok:
            scene = scenes[0]
            ok = (
                scene["location"] == location
                and scene["time_of_day"] == time
                and "INT. INT." not in scene["scene_heading"]
                and (own_number is None or scene["scene_index"] == own_number)
                and (own_number is None or scene["scene_key"] == str(own_number))
            )
        c.check(
            f"heading {line!r}",
            ok,
            repr(scenes[0] if scenes else scenes),
        )


def check_shot_ids(c: Checker) -> None:
    cases = [
        ("SC03_SH01", 3, 1),
        ("SC03_SH02", 3, 2),
        ("SC001-SH001", None, 1),
        ("S1_SH2", None, 2),
        ("5", None, 5),
    ]
    for shot_id, scene_index, shot_index in cases:
        row = f"shot id,scene id,prompt\n{shot_id},SC03,a prompt\n"
        shots = docs.parse_shot_table(
            ".csv", row.encode(), asset_id="a1", filename="shots.csv", kind="production_shots"
        )
        ok = len(shots) == 1 and shots[0]["shot_index"] == shot_index
        if ok and scene_index is not None:
            ok = shots[0]["scene_index"] == scene_index
        c.check(
            f"shot id {shot_id!r}",
            ok,
            repr(shots[0] if shots else shots),
        )


def xlsx_links_bytes() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Links"
    sheet["A1"] = "shot id"
    sheet["B1"] = "prompt"
    sheet["C1"] = "reference"
    sheet["A2"] = "S01"
    sheet["B2"] = "A market shot"
    sheet["C2"] = "cell hyperlink"
    sheet["C2"].hyperlink = "https://example.com/cell-link"
    sheet["D2"] = '=HYPERLINK("https://example.com/formula-link","Formula label")'
    sheet["E2"] = "see https://example.com/plain-link for details"
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def check_xlsx_links(c: Checker) -> None:
    data = xlsx_links_bytes()
    records = docs.read_table_rows(".xlsx", data)
    linked = []
    for record in records:
        for link in record.get("links", []):
            if link.get("url") in {
                "https://example.com/cell-link",
                "https://example.com/formula-link",
                "https://example.com/plain-link",
            }:
                linked.append(link)
    urls = {link["url"] for link in linked}
    ok = urls == {
        "https://example.com/cell-link",
        "https://example.com/formula-link",
        "https://example.com/plain-link",
    }
    if ok:
        ok = all(
            link.get("sheet") == "Links"
            and link.get("row") == 2
            and link.get("column") in {"C", "D", "E"}
            for link in linked
        )
    c.check("xlsx keeps hyperlink, HYPERLINK formula and plain URL with location", ok, repr(linked))


def check_header_row(c: Checker) -> None:
    csv_data = b"Production Title\n\nshot id,scene id,prompt\nM1,SC01,hello\n"
    records = docs.read_table_rows(".csv", csv_data)
    ok = (
        len(records) == 1
        and records[0]["headers"][:3] == ["shot id", "scene id", "prompt"]
        and records[0]["row_number"] == 4
    )
    c.check("csv finds real header row after title and blank rows", ok, repr(records))

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Shots"
    sheet["A1"] = "Production Title"
    sheet["A3"] = "shot id"
    sheet["B3"] = "scene id"
    sheet["C3"] = "prompt"
    sheet["A4"] = "M1"
    sheet["B4"] = "SC01"
    sheet["C4"] = "hello"
    buffer = io.BytesIO()
    workbook.save(buffer)
    records = docs.read_table_rows(".xlsx", buffer.getvalue())
    ok = (
        len(records) == 1
        and records[0]["headers"][:3] == ["shot id", "scene id", "prompt"]
        and records[0]["row_number"] == 4
    )
    c.check("xlsx finds real header row after title and blank rows", ok, repr(records))


def check_unknown_columns(c: Checker) -> None:
    csv_data = b"scene id,location,time of day,mood note\nS01,MARKET,DAY,tension\n"
    scenes = docs.parse_structured_table(
        ".csv", csv_data, asset_id="a1", filename="scenes.csv"
    )
    ok = len(scenes) == 1 and (scenes[0].get("extra") or {}).get("mood note") == "tension"
    c.check("structured table unknown column kept under extra", ok, repr(scenes))

    shot_data = b"shot id,scene id,prompt,camera mood\nP1,SC01,hold,still\n"
    shots = docs.parse_shot_table(
        ".csv", shot_data, asset_id="a1", filename="shots.csv", kind="production_shots"
    )
    ok = len(shots) == 1 and (shots[0].get("extra") or {}).get("camera mood") == "still"
    c.check("shot table unknown column kept under extra", ok, repr(shots))


def environments_xlsx_bytes() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Environments"
    sheet["A1"] = "Environment Sheet"
    headers = ["id", "name", "layout", "lighting", "prompt", "reference", "formula link", "plain link"]
    for index, header in enumerate(headers, start=1):
        sheet.cell(row=3, column=index, value=header)
    row1 = [
        "ENV1",
        "Neon alley",
        "narrow brick alley",
        "red neon signs",
        "rain-soaked alley",
        "cell link",
        '=HYPERLINK("https://example.com/env-formula","Env formula")',
        "see https://example.com/env-plain for reference",
    ]
    for index, value in enumerate(row1, start=1):
        sheet.cell(row=4, column=index, value=value)
    sheet["F4"].hyperlink = "https://example.com/env-cell"
    row2 = ["ENV2", "Tape room", "corkboard wall", "single warm bulb", "tape room prompt", "https://example.com/env2"]
    for index, value in enumerate(row2, start=1):
        sheet.cell(row=5, column=index, value=value)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


SAMPLE_FILES = [
    {
        "filename": "characters.csv",
        "data": (
            b"id,name,appearance,outfit,prompt,reference,mood\n"
            b"CH1,Maya,short black hair,charcoal trench coat,detective portrait,https://example.com/maya,calm\n"
            b"CH1,Maya,short black hair,red jacket,detective portrait,,calm\n"
            b"CH2,Jon,weathered face,grey hoodie,,https://example.com/jon,\n"
        ),
    },
    {"filename": "environments.xlsx", "data": environments_xlsx_bytes()},
    {
        "filename": "scenes.csv",
        "data": (
            b"scene,heading,location,time,characters,mood\n"
            b"1,INT. NEON ALLEY - NIGHT,NEON ALLEY,NIGHT,Maya,tense\n"
            b"2,INT. TAPE ROOM - NIGHT,TAPE ROOM,NIGHT,Jon,quiet\n"
        ),
    },
    {
        "filename": "screenplay.txt",
        "data": (
            b"1. INT. NEON ALLEY - NIGHT\n\nMAYA\nMira waits near the wall.\n\n"
            b"2. INT. TAPE ROOM - NIGHT\n\nJON\nJon studies the board.\n"
        ),
    },
    {
        "filename": "mastershots.csv",
        "data": (
            b"id,scene,prompt,notes\n"
            b"M1,1,Wide master of the neon alley,wide cover\n"
            b"M2,2,Master of the tape room,insert cover\n"
        ),
    },
    {
        "filename": "production_shots.csv",
        "data": (
            b"scene,shot,take,master shot id,characters,environment,props,lighting,shot type,camera movement,camera angle,prompt,reference,unit\n"
            b'1,SC01_SH01,1,M1,"Maya, Mira",Neon alley,"lamp, tape",red neon,wide,slow push,eye level,rainy alley shot,https://example.com/shot,second unit\n'
            b"1,SC01_SH02,,M1,Maya,Unknown place,,red neon,medium,,low angle,,,\n"
            b"2,SC02_SH01,1,M99,Jon,Tape room,lamp,white bulb,close,static,eye level,tape room shot,,\n"
        ),
    },
    {"filename": "notes.unknown", "data": b"unclassified notes"},
]


def check_ingest_project(c: Checker) -> None:
    project = build_project(SAMPLE_FILES)
    c.check("schema is project.v1", project.get("schema") == "project.v1")
    c.check(
        "entity counts",
        len(project["characters"]) == 2
        and len(project["environments"]) == 2
        and len(project["scenes"]) == 2
        and len(project["master_shots"]) == 2
        and len(project["production_shots"]) == 3,
        repr(
            {
                key: len(project[key])
                for key in (
                    "characters",
                    "environments",
                    "scenes",
                    "master_shots",
                    "production_shots",
                )
            }
        ),
    )

    maya = next((item for item in project["characters"] if item.get("id") == "CH1"), None)
    c.check(
        "character fields, links and extra preserved",
        bool(maya)
        and maya["name"] == "Maya"
        and maya["outfit"] == "charcoal trench coat"
        and maya["links"]
        and any(link["url"] == "https://example.com/maya" for link in maya["links"])
        and (maya.get("extra") or {}).get("mood") == "calm",
        repr(maya),
    )
    c.check(
        "character conflicts recorded instead of overwriting",
        any(
            item.get("item") == "character Maya"
            and item.get("field") == "outfit"
            and set(item.get("values", [])) == {"charcoal trench coat", "red jacket"}
            and len(item.get("sources", [])) == 2
            for item in project["conflicts"]
        ),
        repr(project["conflicts"]),
    )

    alley = next((item for item in project["environments"] if item.get("id") == "ENV1"), None)
    alley_links = (alley or {}).get("links") or []
    c.check(
        "environment xlsx links keep sheet, row and column",
        bool(alley)
        and alley["name"] == "Neon alley"
        and alley["layout"] == "narrow brick alley"
        and {
                    (link["url"], link.get("sheet"), link.get("row"), link.get("column"))
                    for link in alley_links
                }
        >= {
            ("https://example.com/env-cell", "Environments", 4, "F"),
            ("https://example.com/env-formula", "Environments", 4, "G"),
            ("https://example.com/env-plain", "Environments", 4, "H"),
        },
        repr(alley),
    )
    c.check(
        "environment unknown columns kept in extra",
        bool(alley) and bool((alley.get("extra") or {}).get("formula link"))
        and "https://example.com/env-plain" in str((alley.get("extra") or {}).get("plain link")),
        repr((alley or {}).get("extra")),
    )

    scene1 = next((item for item in project["scenes"] if item.get("scene") == "1"), None)
    scene2 = next((item for item in project["scenes"] if item.get("scene") == "2"), None)
    c.check(
        "scene links characters by exact name/id and merges screenplay",
        bool(scene1)
        and scene1["characters"] == ["CH1"]
        and scene1["heading"] == "INT. NEON ALLEY - NIGHT"
        and scene1["location"] == "NEON ALLEY"
        and scene1["time"] == "NIGHT"
        and (scene1.get("extra") or {}).get("mood") == "tense"
        and bool(scene2)
        and scene2["characters"] == ["CH2"],
        repr([scene1, scene2]),
    )

    master1 = next(
        (item for item in project["master_shots"] if item.get("id") == "M1"), None
    )
    c.check(
        "master shot scene link and extra",
        bool(master1)
        and master1["scene"] == "1"
        and master1["prompt"] == "Wide master of the neon alley"
        and (master1.get("extra") or {}).get("notes") == "wide cover",
        repr(master1),
    )

    shots = {item.get("shot"): item for item in project["production_shots"]}
    shot1 = shots.get("SC01_SH01")
    c.check(
        "production shot full linked record and extra",
        bool(shot1)
        and shot1["scene"] == "1"
        and shot1["take"] == "1"
        and shot1["master_shot_ref"] == "M1"
        and shot1["characters"] == ["CH1"]
        and shot1["environment"] == "ENV1"
        and shot1["props"] == ["lamp", "tape"]
        and shot1["lighting"] == "red neon"
        and shot1["shot_type"] == "wide"
        and shot1["camera"] == {"movement": "slow push", "angle": "eye level"}
        and shot1["prompt"] == "rainy alley shot"
        and any(link["url"] == "https://example.com/shot" for link in shot1["links"])
        and (shot1.get("extra") or {}).get("unit") == "second unit",
        repr(shot1),
    )
    shot2 = shots.get("SC01_SH02")
    c.check(
        "missing production values are null/empty plus gaps",
        bool(shot2)
        and shot2["take"] is None
        and shot2["props"] == []
        and shot2["prompt"] is None
        and shot2["camera"]["movement"] is None
        and any(g["item"].endswith("1/SC01_SH02") and g["field"] == "take" for g in project["gaps"])
        and any(g["item"].endswith("1/SC01_SH02") and g["field"] == "prompt" for g in project["gaps"]),
        repr(shot2),
    )
    c.check(
        "uncertain links become gaps and are not guessed",
        bool(shot2)
        and shot2["environment"] is None
        and any(
            g["field"] == "environment" and "Unknown place" in g["question"]
            for g in project["gaps"]
        )
        and any(
            g["field"] == "characters" and "Mira" in g["question"]
            for g in project["gaps"]
        )
        and shots.get("SC02_SH01", {}).get("master_shot_ref") is None
        and any(
            g["field"] == "master_shot_ref" and "M99" in g["question"]
            for g in project["gaps"]
        ),
        repr(project["gaps"]),
    )
    c.check(
        "unclassified file reported as gap, not skipped",
        any(
            g["field"] == "file_type" and g["item"] == "notes.unknown"
            for g in project["gaps"]
        ),
        repr([g for g in project["gaps"] if g["field"] == "file_type"]),
    )
    c.check(
        "every source has file, sheet and row",
        all(
            set(item.get("source", {}).keys()) == {"file", "sheet", "row"}
            for key in (
                "characters",
                "environments",
                "scenes",
                "master_shots",
                "production_shots",
            )
            for item in project[key]
        )
        and all(set(gap.get("source", {}).keys()) == {"file", "sheet", "row"} for gap in project["gaps"]),
        "source shape",
    )
    c.check(
        "classify_file detects types from names and headers",
        classify_file("characters.csv", SAMPLE_FILES[0]["data"]) == "characters"
        and classify_file("environments.xlsx", SAMPLE_FILES[1]["data"]) == "environments"
        and classify_file("scenes.csv", SAMPLE_FILES[2]["data"]) == "scenes"
        and classify_file("screenplay.txt", SAMPLE_FILES[3]["data"]) == "screenplay"
        and classify_file("mastershots.csv", SAMPLE_FILES[4]["data"]) == "master_shots"
        and classify_file("production_shots.csv", SAMPLE_FILES[5]["data"]) == "production_shots"
        and classify_file("notes.unknown", SAMPLE_FILES[6]["data"]) is None,
    )

    screenplay_only = build_project([SAMPLE_FILES[3]])
    c.check(
        "screenplay-only project keeps source row and scene number, uncertain cast is a gap",
        len(screenplay_only["scenes"]) == 2
        and screenplay_only["scenes"][0]["scene"] == "1"
        and screenplay_only["scenes"][0]["source"]
        == {"file": "screenplay.txt", "sheet": None, "row": 1}
        and screenplay_only["scenes"][0]["characters"] == []
        and any(
            gap["item"] == "scene 1"
            and gap["field"] == "characters"
            and "Maya" in gap["question"]
            for gap in screenplay_only["gaps"]
        ),
        repr(screenplay_only["scenes"]) + " | " + repr(screenplay_only["gaps"][:3]),
    )

    json_project = build_project(
        [
            {
                "filename": "knowledge.json",
                "data": json.dumps(
                    {
                        "characters": [
                            {
                                "id": "CH9",
                                "name": "Ravi",
                                "appearance": "tall",
                                "outfit": "blue coat",
                                "prompt": "Ravi portrait",
                                "links": ["https://example.com/ravi"],
                            }
                        ],
                        "environments": [
                            {
                                "id": "ENV9",
                                "name": "Roof",
                                "layout": "open terrace",
                                "lighting": "moonlight",
                                "prompt": "rooftop",
                            }
                        ],
                    }
                ).encode(),
            }
        ]
    )
    c.check(
        "json bundle builds characters and environments with links",
        len(json_project["characters"]) == 1
        and json_project["characters"][0]["id"] == "CH9"
        and json_project["characters"][0]["links"][0]["url"] == "https://example.com/ravi"
        and len(json_project["environments"]) == 1
        and json_project["environments"][0]["name"] == "Roof",
        repr(json_project),
    )

    with tempfile.TemporaryDirectory(prefix="ingest-cli-") as temp_dir:
        folder = Path(temp_dir)
        for item in SAMPLE_FILES:
            (folder / item["filename"]).write_bytes(item["data"])
        out_path = folder / "project.json"
        proc = subprocess.run(
            [
                sys.executable,
                str(Path(__file__).resolve().parent / "ingest_project.py"),
                str(folder),
                "--out",
                str(out_path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        cli_text = proc.stdout + proc.stderr
        cli_project = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {}
        c.check(
            "cli writes project and reports counts, gaps, conflicts and unclassified",
            proc.returncode == 0
            and cli_project.get("schema") == "project.v1"
            and "characters: 2" in cli_text
            and "production_shots: 3" in cli_text
            and "conflicts: 1" in cli_text
            and "gaps:" in cli_text
            and "notes.unknown" in cli_text
            and "Could not classify" in cli_text,
            cli_text[-800:],
        )


def main() -> int:
    checker = Checker()
    check_headings(checker)
    check_shot_ids(checker)
    check_xlsx_links(checker)
    check_header_row(checker)
    check_unknown_columns(checker)
    check_ingest_project(checker)
    print(f"\n{checker.passed} PASS, {checker.failed} FAIL")
    return 0 if checker.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
