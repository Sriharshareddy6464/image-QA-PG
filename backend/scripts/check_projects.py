"""Verify project sessions, document extraction and storage round-trips.

Run (isolated SQLite):
    backend/.venv/Scripts/python.exe backend/scripts/check_projects.py

Run against the configured PostgreSQL database (requires DATABASE_URL):
    docker compose run --rm --no-deps -T backend \
        python scripts/check_projects.py --postgres

No model calls; parsers run on files generated in memory.
"""

import argparse
import asyncio
import io
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import HTTPException  # noqa: E402
from openpyxl import Workbook  # noqa: E402
from pypdf import PdfWriter  # noqa: E402

from app.services.documents import (  # noqa: E402
    extract_document,
    sanitize_filename,
    validate_document,
)
from app.services.project_chat import _context_block  # noqa: E402
from app.services.projects import ProjectStore  # noqa: E402


def check(label: str, condition: bool) -> None:
    print(f"{'PASS' if condition else 'FAIL'}  {label}")
    if not condition:
        raise SystemExit(1)


class FakeUpload:
    def __init__(self, filename: str, data: bytes):
        self.filename = filename
        self.size = len(data)
        self._data = data

    async def read(self) -> bytes:
        return self._data


def xlsx_bytes() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Mastershots"
    sheet.append(["shot_id", "prompt"])
    sheet.append(["S01", "Wide shot of the market at dusk"])
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def docx_bytes() -> bytes:
    from docx import Document

    document = Document()
    document.add_paragraph("INT. MARKET - DUSK")
    document.add_paragraph("MAYA crosses the crowd.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "shot"
    table.cell(0, 1).text = "description"
    table.cell(1, 0).text = "S01"
    table.cell(1, 1).text = "Maya walks"
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def pdf_bytes() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--postgres",
        action="store_true",
        help="Use the configured DATABASE_URL instead of an isolated temporary SQLite file.",
    )
    args = parser.parse_args()

    root = Path(tempfile.mkdtemp(prefix="imgqa-projects-"))

    def build_store() -> ProjectStore:
        if args.postgres:
            return ProjectStore(root / "projects")
        return ProjectStore(root / "projects", db_path=root / "imgqa.db")

    store = build_store()
    baseline_total = store.list_summaries(1, 0)[1] if args.postgres else 0
    project = store.create()
    project_id = project.id
    deleted = False
    try:
        screenplay = b"INT. MARKET - DUSK\n\nMAYA: We should not be here.\n"
        upload = FakeUpload("screenplay.txt", screenplay)
        data, ext, mime = await validate_document("screenplay", upload)
        extraction = extract_document(ext, data)
        check("txt screenplay validates and extracts", extraction["status"] == "ready" and "MAYA" in extraction["text"])
        store.add_file(
            project,
            category="screenplay",
            original_filename=sanitize_filename(upload.filename, "screenplay", ext),
            ext=ext,
            mime_type=mime,
            data=data,
            processing_status=extraction["status"],
            extracted_text=extraction["text"],
            extracted_meta=extraction["meta"],
            error=extraction["error"],
        )

        csv_data = b"scene_id,location,characters\nS01,market,Maya\nS02,rooftop,Maya;Ravi\n"
        upload = FakeUpload("scenes.csv", csv_data)
        data, ext, mime = await validate_document("structured_scene_script", upload)
        extraction = extract_document(ext, data)
        check(
            "csv structured script keeps headers and row count",
            extraction["meta"]["headers"] == ["scene_id", "location", "characters"]
            and extraction["meta"]["row_count"] == 2,
        )

        upload = FakeUpload("mastershots.xlsx", xlsx_bytes())
        data, ext, mime = await validate_document("mastershot_prompts", upload)
        extraction = extract_document(ext, data)
        sheet = extraction["meta"]["sheets"][0]
        check(
            "xlsx preserves sheet name and headers",
            sheet["name"] == "Mastershots" and sheet["headers"] == ["shot_id", "prompt"],
        )
        check("xlsx prompt row retained", "S01" in extraction["text"] and "dusk" in extraction["text"])

        upload = FakeUpload("shot_division.docx", docx_bytes())
        data, ext, mime = await validate_document("shot_division", upload)
        extraction = extract_document(ext, data)
        check("docx paragraphs and tables extracted", "MAYA" in extraction["text"] and "Maya walks" in extraction["text"])

        upload = FakeUpload("blank.pdf", pdf_bytes())
        data, ext, mime = await validate_document("knowledge_file", upload)
        extraction = extract_document(ext, data)
        check(
            "pdf opens but empty text is reported as failed",
            extraction["status"] == "failed" and "No readable text" in extraction["error"],
        )

        invalid_json = FakeUpload("bad.json", b"{not json")
        _, ext, _ = await validate_document("structured_scene_script", invalid_json)
        extraction = extract_document(ext, invalid_json._data)
        check("invalid json is stored as failed extraction", extraction["status"] == "failed" and "Invalid JSON" in extraction["error"])

        rejected = False
        try:
            await validate_document("screenplay", FakeUpload("script.xls", b"legacy"))
        except HTTPException as exc:
            rejected = exc.status_code == 415 and "xlsx" in exc.detail.lower()
        check("legacy .xls is rejected with guidance", rejected)

        rejected = False
        try:
            await validate_document("mastershot_prompts", FakeUpload("notes.txt", b"hello"))
        except HTTPException as exc:
            rejected = exc.status_code == 415
        check("format outside category allow-list is rejected", rejected)

        long_text = "shot " * 2000
        record = store.add_file(
            project,
            category="production_shot_prompts",
            original_filename="long.csv",
            ext=".csv",
            mime_type="text/csv",
            data=b"shot\n" + long_text.encode(),
            processing_status="ready",
            extracted_text=long_text,
            extracted_meta={"row_count": 1},
            error=None,
        )
        context = _context_block(project)
        check("context discloses excerpt truncation", "[excerpt truncated" in context)
        check("context labels the category", "[PRODUCTION_SHOT_PROMPTS]" in context)

        store.append_message(project, role="user", text="What happens in the market scene?")
        store.append_message(project, role="assistant", text="Maya crosses the market.")
        listings, total = store.list_summaries(100, 0)
        listing = next(item for item in listings if item.id == project_id)
        check(
            "project listing counts",
            total == baseline_total + 1 and listing.file_count == 2 and listing.message_count == 2,
        )
        check("project title from first message", listing.title.startswith("What happens"))
        store.close()

        reopened = build_store()
        restored = reopened.get(project_id)
        check("project restored after re-open", restored is not None and len(restored.files) == 2)
        check("extracted text persisted", any("MAYA" in (f.extracted_text or "") for f in restored.files))
        check("download bytes readable", reopened.file_path(record).read_bytes() == b"shot\n" + long_text.encode())

        ok = reopened.remove_file(restored, record.id)
        check("file removal", ok and len(restored.files) == 1)
        reopened.delete(project_id)
        deleted = True
        check("cascade delete", reopened.get(project_id) is None and not (root / "projects" / project_id).exists())
        reopened.close()
        print("\nProject persistence check complete.")
    finally:
        if not deleted:
            cleanup = build_store()
            try:
                if cleanup.get(project_id) is not None:
                    cleanup.delete(project_id)
            finally:
                cleanup.close()


if __name__ == "__main__":
    asyncio.run(main())
