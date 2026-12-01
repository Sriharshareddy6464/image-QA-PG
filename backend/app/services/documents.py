import csv
import io
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException, UploadFile

from app.config import MAX_DOCUMENT_BYTES

EXTRACT_STORE_CAP = 500_000
TEXT_PREVIEW_ROWS = 2000
SHEET_PREVIEW_ROWS = 500
MAX_PDF_PAGES = 200


@dataclass(frozen=True)
class Category:
    label: str
    description: str
    extensions: tuple[str, ...]


CATEGORIES: dict[str, Category] = {
    "screenplay": Category(
        "Screenplay Script",
        "Original screenplay or dialogue/script document.",
        (".pdf", ".docx", ".txt", ".md"),
    ),
    "structured_scene_script": Category(
        "Structured Scene Script",
        "Scene-wise structured script data.",
        (".json", ".xlsx", ".csv"),
    ),
    "knowledge_file": Category(
        "Knowledge File",
        "Consolidated production knowledge: characters, prompts and reference links.",
        (".json", ".xlsx", ".csv", ".md", ".pdf"),
    ),
    "shot_division": Category(
        "Shot Division",
        "Breakdown of a scene into individual shots.",
        (".xlsx", ".csv", ".pdf", ".docx", ".json"),
    ),
    "mastershot_prompts": Category(
        "Mastershot Excel",
        "Spreadsheet containing mastershot prompts.",
        (".xlsx", ".csv"),
    ),
    "production_shot_prompts": Category(
        "Production Shots Excel",
        "Spreadsheet containing production-shot prompts.",
        (".xlsx", ".csv"),
    ),
}

EXT_MIME = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv",
    ".json": "application/json",
    ".txt": "text/plain",
    ".md": "text/markdown",
}

TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".json"}


def sanitize_filename(raw: str | None, category: str, ext: str) -> str:
    name = Path(raw or "").name
    name = "".join(ch for ch in name if ch >= " " and ch != "\x7f").strip()
    if not name or name in {".", ".."}:
        name = f"{category}{ext}"
    return name[:120]


def _decode_text(data: bytes) -> str | None:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return None


def _check_signature(ext: str, data: bytes) -> None:
    if ext == ".pdf" and not data.lstrip().startswith(b"%PDF-"):
        raise HTTPException(status_code=415, detail="File content is not a valid PDF.")
    if ext in {".docx", ".xlsx"}:
        if not zipfile.is_zipfile(io.BytesIO(data)):
            raise HTTPException(status_code=415, detail=f"File content is not a valid {ext} file.")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            required = "word/document.xml" if ext == ".docx" else "xl/workbook.xml"
            if required not in archive.namelist():
                raise HTTPException(
                    status_code=415,
                    detail=f"File content is not a valid {ext} file.",
                )
    if ext in TEXT_EXTENSIONS and _decode_text(data) is None:
        raise HTTPException(
            status_code=415,
            detail="File is not readable UTF-8/Windows-1252 text.",
        )


async def validate_document(category: str, upload: UploadFile) -> tuple[bytes, str, str]:
    meta = CATEGORIES.get(category)
    if meta is None:
        raise HTTPException(
            status_code=400,
            detail=f"category: must be one of {', '.join(sorted(CATEGORIES))}.",
        )

    ext = Path(upload.filename or "").suffix.lower()
    if ext == ".xls":
        raise HTTPException(
            status_code=415,
            detail="Legacy .xls is not supported. Save the workbook as .xlsx and upload again.",
        )
    if ext not in meta.extensions:
        raise HTTPException(
            status_code=415,
            detail=(
                f"{meta.label}: unsupported format '{ext or 'unknown'}'. "
                f"Use {', '.join(meta.extensions)}."
            ),
        )

    if upload.size is not None and upload.size > MAX_DOCUMENT_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds the {MAX_DOCUMENT_BYTES // (1024 * 1024)} MB limit.",
        )

    data = await upload.read()
    if not data:
        raise HTTPException(status_code=400, detail="File is empty.")
    if len(data) > MAX_DOCUMENT_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds the {MAX_DOCUMENT_BYTES // (1024 * 1024)} MB limit.",
        )

    _check_signature(ext, data)
    return data, ext, EXT_MIME[ext]


def _truncate(text: str, cap: int) -> tuple[str, bool]:
    if len(text) <= cap:
        return text, False
    return text[:cap] + "\n[extraction truncated by IMG QA]", True


def _extract_text_file(ext: str, data: bytes) -> dict:
    text = _decode_text(data) or ""
    meta: dict = {}
    if ext == ".json":
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON: {exc.msg} (line {exc.lineno})") from exc
        text = json.dumps(parsed, indent=2, ensure_ascii=False)
        if isinstance(parsed, dict):
            meta = {"type": "object", "keys": list(parsed)[:50]}
        elif isinstance(parsed, list):
            meta = {"type": "array", "items": len(parsed)}
    elif ext == ".csv":
        reader = csv.reader(io.StringIO(text))
        rows = list(reader)
        if not rows:
            raise ValueError("CSV file has no rows.")
        headers = rows[0]
        preview = rows[:TEXT_PREVIEW_ROWS]
        body = [f"HEADERS: {' | '.join(headers)}"]
        for index, row in enumerate(preview[1:], start=1):
            body.append(f"ROW {index}: {' | '.join(row)}")
        text = "\n".join(body)
        meta = {
            "headers": headers[:50],
            "row_count": max(len(rows) - 1, 0),
            "truncated": len(rows) > TEXT_PREVIEW_ROWS,
        }
    return {"text": text, "meta": meta}


def _extract_docx(data: bytes) -> dict:
    from docx import Document

    document = Document(io.BytesIO(data))
    blocks: list[str] = []
    for paragraph in document.paragraphs:
        if paragraph.text.strip():
            blocks.append(paragraph.text.strip())
    for table_index, table in enumerate(document.tables, start=1):
        blocks.append(f"TABLE {table_index}")
        for row in table.rows:
            blocks.append(" | ".join(cell.text.strip() for cell in row.cells))
    return {
        "text": "\n".join(blocks),
        "meta": {"paragraphs": len(document.paragraphs), "tables": len(document.tables)},
    }


def _cell(value) -> str:
    if value is None:
        return ""
    return str(value)


def _extract_xlsx(data: bytes) -> dict:
    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    blocks: list[str] = []
    sheets: list[dict] = []
    for sheet in workbook.worksheets:
        blocks.append(f"SHEET: {sheet.title}")
        row_count = 0
        headers: list[str] = []
        previewed = 0
        for row in sheet.iter_rows(values_only=True):
            if not any(value is not None for value in row):
                continue
            row_count += 1
            values = [_cell(value) for value in row]
            if not headers:
                headers = values[:50]
                blocks.append(f"HEADERS: {' | '.join(headers)}")
                continue
            if previewed < SHEET_PREVIEW_ROWS:
                previewed += 1
                blocks.append(f"ROW {previewed}: {' | '.join(values)}")
        sheets.append(
            {
                "name": sheet.title,
                "headers": headers,
                "row_count": row_count,
                "truncated": previewed >= SHEET_PREVIEW_ROWS,
            }
        )
    workbook.close()
    return {"text": "\n".join(blocks), "meta": {"sheets": sheets}}


def _extract_pdf(data: bytes) -> dict:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages = reader.pages[:MAX_PDF_PAGES]
    text = "\n".join((page.extract_text() or "").strip() for page in pages)
    return {
        "text": text,
        "meta": {
            "pages": len(reader.pages),
            "pages_read": len(pages),
            "truncated": len(reader.pages) > MAX_PDF_PAGES,
        },
    }


def extract_document(ext: str, data: bytes) -> dict:
    """Return {status, text, meta, error} for a validated document."""
    try:
        if ext in TEXT_EXTENSIONS:
            parsed = _extract_text_file(ext, data)
        elif ext == ".docx":
            parsed = _extract_docx(data)
        elif ext == ".xlsx":
            parsed = _extract_xlsx(data)
        elif ext == ".pdf":
            parsed = _extract_pdf(data)
        else:
            return {
                "status": "unsupported",
                "text": None,
                "meta": None,
                "error": f"No parser for {ext}.",
            }
    except Exception as exc:  # parser failures stay visible, not fatal
        return {
            "status": "failed",
            "text": None,
            "meta": None,
            "error": f"Could not parse the file: {str(exc)[:280]}",
        }

    text, truncated = _truncate(parsed["text"].strip(), EXTRACT_STORE_CAP)
    meta = parsed["meta"] or {}
    if truncated:
        meta["truncated"] = True
    if not text:
        return {
            "status": "failed",
            "text": None,
            "meta": meta,
            "error": "No readable text was extracted. The file may be empty or scanned.",
        }
    return {"status": "ready", "text": text, "meta": meta, "error": None}
