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
import zipfile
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
        ("EXT STREET - NIGHT", None, "STREET", "NIGHT"),
        ("12) INT. HALL - DAY", 12, "HALL", "DAY"),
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

    shots = {item.get("shot_id"): item for item in project["production_shots"]}
    shot1 = shots.get("SC01_SH01")
    c.check(
        "production shot full linked record and extra",
        bool(shot1)
        and shot1["scene"] == "1"
        and shot1["shot"] == 1
        and shot1["take"] == 1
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


def workbook_bytes(sheets: list[tuple[str, list[list[str]]]]) -> bytes:
    workbook = Workbook()
    workbook.remove(workbook.active)
    for title, rows in sheets:
        sheet = workbook.create_sheet(title)
        for row in rows:
            sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def check_ing2_classification(c: Checker) -> None:
    tabs_book = workbook_bytes(
        [
            (
                "Characters",
                [
                    ["name", "appearance", "outfit", "prompt"],
                    ["Maya", "short hair", "trench coat", "portrait"],
                ],
            ),
            (
                "Environments",
                [
                    ["name", "layout", "lighting", "prompt"],
                    ["Neon alley", "narrow", "neon signs", "alley prompt"],
                ],
            ),
        ]
    )
    tabs_project = build_project(
        [{"filename": "Character_and_Environment_KB.xlsx", "data": tabs_book}]
    )
    c.check(
        "ING2-1 workbook tabs classify by headers/sheet name not filename",
        len(tabs_project["characters"]) == 1
        and tabs_project["characters"][0]["name"] == "Maya"
        and len(tabs_project["environments"]) == 1
        and tabs_project["environments"][0]["name"] == "Neon alley",
        repr(
            {
                "characters": tabs_project["characters"],
                "environments": tabs_project["environments"],
                "gaps": tabs_project["gaps"],
            }
        ),
    )
    c.check(
        "ING2-1 classify_file reports both sheet kinds",
        set(str(classify_file("Character_and_Environment_KB.xlsx", tabs_book)).split("+"))
        == {"characters", "environments"},
        repr(classify_file("Character_and_Environment_KB.xlsx", tabs_book)),
    )

    ambiguous_sheet_book = workbook_bytes(
        [
            (
                "Characters",
                [
                    ["name", "description", "prompt"],
                    ["Maya", "short hair", "portrait"],
                ],
            ),
            (
                "Environments",
                [
                    ["name", "description", "prompt"],
                    ["Neon alley", "narrow brick alley", "alley prompt"],
                ],
            ),
        ]
    )
    ambiguous_project = build_project(
        [{"filename": "Character_and_Environment_KB.xlsx", "data": ambiguous_sheet_book}]
    )
    c.check(
        "ING2-1 sheet name classifies when headers are ambiguous",
        len(ambiguous_project["characters"]) == 1
        and len(ambiguous_project["environments"]) == 1,
        repr(
            {
                "characters": ambiguous_project["characters"],
                "environments": ambiguous_project["environments"],
            }
        ),
    )

    headers_first_book = workbook_bytes(
        [
            (
                "Characters",
                [
                    ["name", "layout", "lighting", "prompt"],
                    ["Wrong tab label", "open", "moonlight", "env prompt"],
                ],
            )
        ]
    )
    headers_first = build_project(
        [{"filename": "characters.xlsx", "data": headers_first_book}]
    )
    c.check(
        "ING2-1 headers override sheet name and filename",
        len(headers_first["environments"]) == 1 and not headers_first["characters"],
        repr(
            {
                "characters": headers_first["characters"],
                "environments": headers_first["environments"],
            }
        ),
    )

    mixed_book = workbook_bytes(
        [
            (
                "Knowledge",
                [
                    ["type", "name", "appearance", "outfit", "layout", "lighting", "prompt"],
                    ["Character", "Maya", "short hair", "trench coat", "", "", "portrait"],
                    ["Environment", "Neon alley", "", "", "narrow", "neon signs", "alley prompt"],
                ],
            )
        ]
    )
    mixed_project = build_project(
        [{"filename": "Character_and_Environment_KB.xlsx", "data": mixed_book}]
    )
    c.check(
        "ING2-1 one tab with type column splits characters and environments",
        len(mixed_project["characters"]) == 1
        and mixed_project["characters"][0]["name"] == "Maya"
        and len(mixed_project["environments"]) == 1
        and mixed_project["environments"][0]["name"] == "Neon alley",
        repr(
            {
                "characters": mixed_project["characters"],
                "environments": mixed_project["environments"],
                "gaps": mixed_project["gaps"],
            }
        ),
    )

    no_type_book = workbook_bytes(
        [
            (
                "Knowledge",
                [
                    ["name", "appearance", "outfit", "layout", "lighting", "prompt"],
                    ["Maya", "short hair", "trench coat", "", "", "portrait"],
                    ["Neon alley", "", "", "narrow", "neon signs", "alley prompt"],
                ],
            )
        ]
    )
    no_type_project = build_project(
        [{"filename": "Character_and_Environment_KB.xlsx", "data": no_type_book}]
    )
    c.check(
        "ING2-1 mixed tab without type column is a gap, not a guess",
        not no_type_project["characters"]
        and not no_type_project["environments"]
        and any(
            gap.get("field") == "file_type" and "Knowledge" in str(gap.get("item"))
            for gap in no_type_project["gaps"]
        ),
        repr(
            {
                "characters": no_type_project["characters"],
                "environments": no_type_project["environments"],
                "gaps": no_type_project["gaps"],
            }
        ),
    )


def check_ing2_shot_identity(c: Checker) -> None:
    files = [
        {
            "filename": "scenes.csv",
            "data": b"scene,heading,location,time,characters\n1,INT. ALLEY - NIGHT,ALLEY,NIGHT,\n",
        },
        {
            "filename": "production_shots.csv",
            "data": (
                b"scene,shot,take,prompt\n"
                b"1,SC01_SH01,1,take one shot\n"
                b"1,SC01_SH01,2,take two shot\n"
                b"1,SC01_SH01,1,changed take one\n"
            ),
        },
    ]
    project = build_project(files)
    shots = project["production_shots"]
    conflicts = [
        item for item in project["conflicts"] if item.get("field") in {"take", "prompt"}
    ]
    c.check(
        "ING2-2 production shot identity includes scene + shot + take",
        len(shots) == 2
        and {str(item.get("take")) for item in shots} == {"1", "2"}
        and len(conflicts) == 1
        and conflicts[0].get("field") == "prompt"
        and set(conflicts[0].get("values", []))
        == {"take one shot", "changed take one"},
        repr({"shots": shots, "conflicts": project["conflicts"]}),
    )


def check_ing2_id_normalization(c: Checker) -> None:
    files = [
        {
            "filename": "scenes.csv",
            "data": (
                b"scene,heading,location,time,characters\n"
                b"SC001,INT. ALLEY - NIGHT,ALLEY,NIGHT,\n"
            ),
        },
        {
            "filename": "mastershots.csv",
            "data": b"id,scene,prompt\nMS01,Scene 1,wide master\n",
        },
        {
            "filename": "production_shots.csv",
            "data": (
                b"scene,shot,take,master shot id,prompt\n"
                b"1,SH01,1,MS1,shot one\n"
                b"01,1,2,MS01,shot two\n"
                b"SC01,SH001,3,MS001,shot three\n"
                b"SC001,Shot 1,4,Master Shot 1,shot four\n"
                b"Scene 1,SC01_SH01,5,MS1,shot five\n"
                b"SH01,SC01_SH01,6,MS01,wrong scene type\n"
            ),
        },
    ]
    project = build_project(files)
    shots = project["production_shots"]
    resolved = [shot for shot in shots if str(shot.get("take")) != "6"]
    wrong = next((shot for shot in shots if str(shot.get("take")) == "6"), None)
    scene_gaps = [gap for gap in project["gaps"] if gap.get("field") == "scene"]
    c.check(
        "ING2-3 scene, shot and master IDs normalise for matching only",
        len(project["scenes"]) == 1
        and project["scenes"][0]["scene"] == "SC001"
        and len(project["master_shots"]) == 1
        and project["master_shots"][0]["scene"] == "SC001"
        and len(shots) == 6
        and all(shot.get("scene") == "SC001" for shot in resolved)
        and all(shot.get("master_shot_ref") == "MS01" for shot in resolved)
        and len(scene_gaps) == 1
        and wrong is not None
        and wrong.get("scene") is None,
        repr(
            {
                "scenes": project["scenes"],
                "master_shots": project["master_shots"],
                "shots": shots,
                "gaps": project["gaps"],
            }
        ),
    )


def check_ing2_name_matching(c: Checker) -> None:
    files = [
        {
            "filename": "characters.csv",
            "data": (
                b"id,name,appearance,outfit,prompt\n"
                b"CH1,Maya,short hair,coat,portrait one\n"
                b"CH2,Maya Rao,tall,cloak,portrait two\n"
                b"CH3,Jon,beard,hoodie,portrait three\n"
                b"CH4,Twin,left,red,portrait four\n"
                b"CH5,Twin,right,blue,portrait five\n"
            ),
        },
        {
            "filename": "scenes.csv",
            "data": (
                b"scene,heading,location,time,characters\n"
                b"1,INT. A - DAY,A,DAY,  MAYA  \n"
                b"2,INT. B - DAY,B,DAY,  maya   rao \n"
                b"3,INT. C - DAY,C,DAY,Twin\n"
                b"4,INT. D - DAY,D,DAY,Maya Rao Extra\n"
                b"5,INT. E - DAY,E,DAY,jon\n"
            ),
        },
    ]
    project = build_project(files)
    scenes = {item["scene"]: item for item in project["scenes"]}
    char_gaps = [gap for gap in project["gaps"] if gap.get("field") == "characters"]
    c.check(
        "ING2-4 names ignore case/spaces, close names differ, multiple matches gap",
        len(project["characters"]) == 5
        and scenes["1"]["characters"] == ["CH1"]
        and scenes["2"]["characters"] == ["CH2"]
        and scenes["3"]["characters"] == []
        and scenes["4"]["characters"] == []
        and scenes["5"]["characters"] == ["CH3"]
        and len(char_gaps) == 2
        and any("Twin" in str(gap.get("question")) for gap in char_gaps)
        and any("Maya Rao Extra" in str(gap.get("question")) for gap in char_gaps),
        repr(
            {
                "characters": project["characters"],
                "scenes": project["scenes"],
                "gaps": project["gaps"],
            }
        ),
    )


def check_ing2_raw_references(c: Checker) -> None:
    files = [
        {
            "filename": "characters.csv",
            "data": b"id,name,appearance,outfit,prompt\nCH1,Maya,short hair,coat,portrait\n",
        },
        {
            "filename": "scenes.csv",
            "data": b"scene,heading,location,time,characters\n1,INT. ALLEY - NIGHT,ALLEY,NIGHT,\n",
        },
        {
            "filename": "production_shots.csv",
            "data": (
                b"scene,shot,take,master shot ref,characters,environment,prompt\n"
                b'SC99,SC01_SH01,1,M99,"Mira, Maya",Unknown place,unresolved shot\n'
                b"SC01,SC01_SH02,2,,Maya,,resolved scene shot\n"
            ),
        },
    ]
    project = build_project(files)
    shots = {shot.get("prompt"): shot for shot in project["production_shots"]}
    first = shots.get("unresolved shot") or {}
    second = shots.get("resolved scene shot") or {}
    c.check(
        "ING2-5 unresolved references keep original text in raw",
        first.get("raw")
        == {
            "scene": "SC99",
            "time": None,
            "characters": ["Mira", "Maya"],
            "environment": "Unknown place",
            "master_shot_ref": "M99",
        }
        and first.get("scene") is None
        and first.get("environment") is None
        and first.get("master_shot_ref") is None
        and first.get("characters") == ["CH1"]
        and second.get("raw")
        == {
            "scene": "SC01",
            "time": None,
            "characters": ["Maya"],
            "environment": None,
            "master_shot_ref": None,
        }
        and second.get("scene") == "1"
        and any(
            gap.get("field") == "environment" and "Unknown place" in str(gap.get("question"))
            for gap in project["gaps"]
        )
        and any(
            gap.get("field") == "master_shot_ref" and "M99" in str(gap.get("question"))
            for gap in project["gaps"]
        )
        and any(
            gap.get("field") == "characters" and "Mira" in str(gap.get("question"))
            for gap in project["gaps"]
        )
        and any(
            gap.get("field") == "scene" and "SC99" in str(gap.get("question"))
            for gap in project["gaps"]
        ),
        repr(
            {
                "shots": project["production_shots"],
                "gaps": project["gaps"],
            }
        ),
    )


def merged_cells_xlsx_bytes() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Merged"
    sheet.append(["a", "b", "c", "d", "e"])
    sheet["A2"] = "down"
    sheet["B2"] = "across"
    sheet["E2"] = "tail"
    sheet["E3"] = "row3"
    sheet.merge_cells("A2:A3")
    sheet.merge_cells("B2:C2")
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def merged_shots_xlsx_bytes() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Production Shots"
    sheet.append(["scene", "shot", "take", "prompt"])
    sheet["A2"] = "1"
    sheet["B2"] = "SC01_SH01"
    sheet["C2"] = "1"
    sheet["D2"] = "merged prompt one"
    sheet["B3"] = "SC01_SH02"
    sheet["C3"] = "1"
    sheet["D3"] = "merged prompt two"
    sheet["B4"] = "SC01_SH03"
    sheet["C4"] = "1"
    sheet["D4"] = "merged prompt three"
    sheet.merge_cells("A2:A4")
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def check_ing2_merged_cells(c: Checker) -> None:
    records = docs.read_table_rows(".xlsx", merged_cells_xlsx_bytes())
    rows = {record["row_number"]: record["row"] for record in records}
    row2 = rows.get(2, [])
    row3 = rows.get(3, [])
    c.check(
        "ING2-6 merged cells fill down and across, ordinary blanks stay blank",
        len(row2) >= 5
        and row2[0] == "down"
        and row2[1] == "across"
        and row2[2] == "across"
        and (len(row2) < 4 or not str(row2[3]).strip())
        and row2[4] == "tail"
        and bool(row3)
        and row3[0] == "down",
        repr({"row2": row2, "row3": row3, "records": records}),
    )

    files = [
        {
            "filename": "scenes.csv",
            "data": b"scene,heading,location,time,characters\n1,INT. ALLEY - NIGHT,ALLEY,NIGHT,\n",
        },
        {"filename": "production_shots.xlsx", "data": merged_shots_xlsx_bytes()},
    ]
    project = build_project(files)
    shots = project["production_shots"]
    c.check(
        "ING2-6 project keeps filled merged scene value on every shot",
        len(shots) == 3
        and all(str(shot.get("scene")) == "1" for shot in shots)
        and {shot.get("prompt") for shot in shots}
        == {"merged prompt one", "merged prompt two", "merged prompt three"},
        repr({"shots": shots, "gaps": project["gaps"]}),
    )


def formula_xlsx_bytes(cached_prompt: str | None = None) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Production Shots"
    sheet.append(["scene", "shot", "take", "prompt", "reference"])
    sheet["A2"] = "1"
    sheet["B2"] = "SC01_SH01"
    sheet["C2"] = "1"
    sheet["D2"] = "=1+1"
    sheet["E2"] = '=HYPERLINK("https://example.com/formula-link","Formula label")'
    buffer = io.BytesIO()
    workbook.save(buffer)
    if cached_prompt is None:
        return buffer.getvalue()
    source = zipfile.ZipFile(io.BytesIO(buffer.getvalue()))
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                text = data.decode("utf-8")
                text = text.replace(
                    '<c r="D2"><f>1+1</f><v></v></c>',
                    f'<c r="D2" t="str"><f>1+1</f><v>{cached_prompt}</v></c>',
                )
                data = text.encode("utf-8")
            target.writestr(item, data)
    return output.getvalue()


def check_ing2_formula_cells(c: Checker) -> None:
    scenes = {
        "filename": "scenes.csv",
        "data": b"scene,heading,location,time,characters\n1,INT. ALLEY - NIGHT,ALLEY,NIGHT,\n",
    }
    uncached = build_project(
        [scenes, {"filename": "production_shots.xlsx", "data": formula_xlsx_bytes()}]
    )
    shot = uncached["production_shots"][0] if uncached["production_shots"] else {}
    formula_gaps = [
        gap
        for gap in uncached["gaps"]
        if gap.get("field") == "prompt" and "formula" in str(gap.get("question")).lower()
    ]
    c.check(
        "ING2-7 uncached formula is null plus gap and HYPERLINK link still works",
        shot.get("prompt") is None
        and any(
            link.get("url") == "https://example.com/formula-link"
            for link in shot.get("links", [])
        )
        and bool(formula_gaps),
        repr({"shot": shot, "gaps": uncached["gaps"]}),
    )

    cached = build_project(
        [
            scenes,
            {
                "filename": "production_shots.xlsx",
                "data": formula_xlsx_bytes("cached prompt"),
            },
        ]
    )
    cached_shot = cached["production_shots"][0] if cached["production_shots"] else {}
    cached_gaps = [
        gap
        for gap in cached["gaps"]
        if gap.get("field") == "prompt" and "formula" in str(gap.get("question")).lower()
    ]
    c.check(
        "ING2-7 formula with saved result uses cached value",
        cached_shot.get("prompt") == "cached prompt"
        and not cached_gaps
        and any(
            link.get("url") == "https://example.com/formula-link"
            for link in cached_shot.get("links", [])
        ),
        repr({"shot": cached_shot, "gaps": cached["gaps"]}),
    )


def check_ing2_production_output(c: Checker) -> None:
    files = [
        {
            "filename": "scenes.csv",
            "data": (
                b"scene,heading,location,time,characters\n"
                b"1,INT. ALLEY - NIGHT,ALLEY,NIGHT,\n"
                b"2,INT. ROOM - DAY,ROOM,DAY,\n"
            ),
        },
        {
            "filename": "production_shots.csv",
            "data": (
                b"scene,shot,take,prompt\n"
                b"1,SC01_SH01,1,first shot\n"
                b",SC02_SH03,2,inferred scene shot\n"
                b"1,SC01_SH02,,missing take shot\n"
            ),
        },
    ]
    project = build_project(files)
    shots = {shot.get("prompt"): shot for shot in project["production_shots"]}
    first = shots.get("first shot") or {}
    inferred = shots.get("inferred scene shot") or {}
    missing = shots.get("missing take shot") or {}
    c.check(
        "ING2-8 production shots expose numeric shot/take, shot_id and infer scene from shot_id",
        first.get("shot") == 1
        and first.get("shot_id") == "SC01_SH01"
        and first.get("take") == 1
        and first.get("scene") == "1"
        and inferred.get("shot") == 3
        and inferred.get("shot_id") == "SC02_SH03"
        and inferred.get("take") == 2
        and inferred.get("scene") == "2"
        and (inferred.get("raw") or {}).get("scene") is None
        and missing.get("shot") == 2
        and missing.get("shot_id") == "SC01_SH02"
        and missing.get("take") is None
        and missing.get("scene") == "1",
        repr(project["production_shots"]),
    )


def check_ing2_gap_levels_and_grouping(c: Checker) -> None:
    rows = [b"scene,shot,take,characters,environment,prompt,props\n"]
    for index in range(1, 101):
        rows.append(
            f"10,SC10_SH{index:03d},,Maya,Neon alley,shot {index},\n".encode()
        )
    many_project = build_project(
        [
            {
                "filename": "scenes.csv",
                "data": b"scene,heading,location,time,characters\n10,INT. ALLEY - NIGHT,ALLEY,NIGHT,\n",
            },
            {
                "filename": "characters.csv",
                "data": b"id,name,appearance,outfit,prompt\nCH1,Maya,short hair,coat,portrait\n",
            },
            {
                "filename": "environments.csv",
                "data": b"id,name,layout,lighting,prompt\nENV1,Neon alley,narrow,neon,alley prompt\n",
            },
            {
                "filename": "production_shots.csv",
                "data": b"".join(rows),
            },
        ]
    )
    shots = many_project["production_shots"]
    props_gaps = [gap for gap in many_project["gaps"] if gap.get("field") == "props"]
    take_gaps = [gap for gap in many_project["gaps"] if gap.get("field") == "take"]
    c.check(
        "ING2-9 levels plus grouped same questions with items; numbers and missing take preserved",
        len(shots) == 100
        and {shot.get("shot") for shot in shots} == set(range(1, 101))
        and all(shot.get("scene") == "10" for shot in shots)
        and all(shot.get("take") is None for shot in shots)
        and len(props_gaps) == 1
        and props_gaps[0].get("level") == "optional"
        and len(props_gaps[0].get("items", [])) == 100
        and len(take_gaps) == 1
        and take_gaps[0].get("level") == "optional"
        and len(take_gaps[0].get("items", [])) == 100,
        repr(
            {
                "props_gaps": props_gaps[:1],
                "take_gaps": take_gaps[:1],
                "shots": shots[:2],
            }
        ),
    )

    level_project = build_project(
        [
            {
                "filename": "production_shots.csv",
                "data": (
                    b"scene,shot,take,characters,environment,prompt,props\n"
                    b",,,, ,hello,\n"
                    b",SH02,,Maya,Neon alley,,\n"
                ),
            },
            {"filename": "notes.unknown", "data": b"unclassified"},
        ]
    )
    gaps = level_project["gaps"]
    levels_by_field: dict[str, set[str]] = {}
    for gap in gaps:
        levels_by_field.setdefault(gap.get("field"), set()).add(gap.get("level"))
    required_fields = ("scene", "shot", "characters", "environment", "prompt")
    optional_fields = ("props", "take", "file_type", "lighting", "master_shot_ref")
    scene_gaps = [gap for gap in gaps if gap.get("field") == "scene"]
    c.check(
        "ING2-9 every gap has level; required fields required and others optional",
        all(gap.get("level") in {"required", "optional"} for gap in gaps)
        and all(levels_by_field.get(field) == {"required"} for field in required_fields)
        and all(levels_by_field.get(field) == {"optional"} for field in optional_fields)
        and len(scene_gaps) == 1
        and len(scene_gaps[0].get("items", [])) == 2,
        repr({"levels": levels_by_field, "scene_gaps": scene_gaps, "gaps": gaps}),
    )


def check_ing2_unnumbered_scenes(c: Checker) -> None:
    script = (
        "INT. MARKET - DAY\n\nMAYA\nwalks.\n\n"
        "1. INT. ALLEY - NIGHT\n\nMAYA\nwaits.\n"
    )
    parsed = docs.parse_screenplay(script, asset_id="a1", filename="script.txt")
    project = build_project(
        [{"filename": "script.txt", "data": script.encode("utf-8")}]
    )
    scenes = project["scenes"]
    unnumbered = [scene for scene in scenes if scene.get("scene") is None]
    numbered = [scene for scene in scenes if scene.get("scene") == "1"]
    c.check(
        "ING2-10 unnumbered screenplay scene never merges with numbered scene and adds a gap",
        len(parsed) == 2
        and parsed[0].get("scene_index") is None
        and not parsed[0].get("scene_key")
        and parsed[1].get("scene_index") == 1
        and parsed[1].get("scene_key") == "1"
        and len(scenes) == 2
        and len(unnumbered) == 1
        and len(numbered) == 1
        and unnumbered[0].get("heading") == "INT. MARKET - DAY"
        and numbered[0].get("heading") == "INT. ALLEY - NIGHT"
        and any(
            gap.get("field") == "scene"
            and gap.get("level") == "required"
            for gap in project["gaps"]
        ),
        repr({"parsed": parsed, "scenes": scenes, "gaps": project["gaps"]}),
    )

    table_project = build_project(
        [
            {
                "filename": "scenes.csv",
                "data": (
                    b"scene,heading,location,time,characters\n"
                    b",INT. MARKET - DAY,MARKET,DAY,\n"
                    b"1,INT. ALLEY - NIGHT,ALLEY,NIGHT,\n"
                ),
            }
        ]
    )
    table_scenes = docs.parse_structured_table(
        ".csv",
        b"scene,heading,location,time,characters\n"
        b",INT. MARKET - DAY,MARKET,DAY,\n"
        b"1,INT. ALLEY - NIGHT,ALLEY,NIGHT,\n",
        asset_id="a1",
        filename="scenes.csv",
    )
    c.check(
        "ING2-10 unnumbered table scene keeps blank identity and stays separate with gap",
        len(table_scenes) == 2
        and table_scenes[0].get("scene_index") is None
        and not table_scenes[0].get("scene_key")
        and table_scenes[1].get("scene_index") == 1
        and len(table_project["scenes"]) == 2
        and sum(1 for scene in table_project["scenes"] if scene.get("scene") is None) == 1
        and any(
            gap.get("field") == "scene"
            for gap in table_project["gaps"]
        ),
        repr({"parsed": table_scenes, "project": table_project}),
    )


def check_ing2_heading_multi_dash(c: Checker) -> None:
    heading = docs.parse_scene_heading("INT. MARKET - BACK ROOM - NIGHT")
    c.check(
        "ING2-11 slugline keeps internal dashes in location and last segment as time",
        bool(heading)
        and heading.get("location") == "MARKET - BACK ROOM"
        and heading.get("time_of_day") == "NIGHT"
        and heading.get("heading") == "INT. MARKET - BACK ROOM - NIGHT",
        repr(heading),
    )


def main() -> int:
    checker = Checker()
    check_headings(checker)
    check_shot_ids(checker)
    check_xlsx_links(checker)
    check_header_row(checker)
    check_unknown_columns(checker)
    check_ingest_project(checker)
    check_ing2_classification(checker)
    check_ing2_shot_identity(checker)
    check_ing2_id_normalization(checker)
    check_ing2_name_matching(checker)
    check_ing2_raw_references(checker)
    check_ing2_merged_cells(checker)
    check_ing2_formula_cells(checker)
    check_ing2_production_output(checker)
    check_ing2_gap_levels_and_grouping(checker)
    check_ing2_unnumbered_scenes(checker)
    check_ing2_heading_multi_dash(checker)
    print(f"\n{checker.passed} PASS, {checker.failed} FAIL")
    return 0 if checker.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
