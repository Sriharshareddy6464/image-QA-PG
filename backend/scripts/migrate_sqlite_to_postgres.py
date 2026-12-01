"""Non-destructive SQLite -> PostgreSQL migration for IMG QA.

Reads legacy rows from the SQLite database opened read-only and copies them
into PostgreSQL through SQLAlchemy. Re-running is safe: rows are matched on
their natural ``id`` and existing rows are skipped.

Usage (inside the backend container, where /app/.data is the mounted data dir):

    python scripts/migrate_sqlite_to_postgres.py \
        --source /app/.data/imgqa.db \
        --target "$DATABASE_URL"

Locally:

    .venv/Scripts/python.exe scripts/migrate_sqlite_to_postgres.py \
        --source .data/imgqa.db --target "postgresql+psycopg://..."

The source file is never modified (opened with mode=ro).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import sqlite3

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import models  # noqa: E402  (registers tables)
from app.config import DATABASE_URL, PROJECT_DIR, SESSION_DIR  # noqa: E402
from app.services import database  # noqa: E402

IMAGE_EXTENSIONS = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}

# Parents before children so foreign keys resolve.
TABLES = [
    ("sessions", models.SessionRow.__table__, "id", None),
    ("projects", models.ProjectRow.__table__, "id", None),
    ("assets", models.AssetRow.__table__, "id", "seq"),
    ("messages", models.MessageRow.__table__, "id", "seq"),
    ("project_files", models.ProjectFileRow.__table__, "id", "seq"),
    ("project_messages", models.ProjectMessageRow.__table__, "id", "seq"),
]


def _sqlite_rows(db_path: Path, table: str, order_by: str | None) -> list[dict]:
    uri = f"file:{db_path.as_posix()}?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    connection.row_factory = sqlite3.Row
    try:
        query = f"SELECT * FROM {table}"
        if order_by:
            query += f" ORDER BY {order_by}"
        return [dict(row) for row in connection.execute(query)]
    finally:
        connection.close()


def _target_count(engine, table_name: str) -> int:
    with engine.connect() as connection:
        return connection.execute(text(f"SELECT COUNT(*) FROM {table_name}")).scalar_one()


def _missing_files(assets: list[dict], files: list[dict]) -> list[str]:
    missing = []
    for asset in assets:
        extension = IMAGE_EXTENSIONS.get(asset["mime_type"], "")
        path = SESSION_DIR / asset["session_id"] / f"{asset['id']}{extension}"
        if not path.is_file():
            missing.append(f"asset {asset['id']} -> {path}")
    for record in files:
        path = PROJECT_DIR / record["storage_key"]
        if not path.is_file():
            missing.append(f"project file {record['id']} -> {path}")
    return missing


def _insert_rows(engine, table, rows: list[dict], conflict_columns: list[str]):
    failures: list[dict] = []
    if not rows:
        return failures

    with engine.begin() as connection:
        for row in rows:
            statement = pg_insert(table).on_conflict_do_nothing(
                index_elements=conflict_columns
            )
            try:
                connection.execute(statement, row)
            except SQLAlchemyError as exc:
                failures.append(
                    {"table": table.name, "id": row.get("id"), "error": exc.__class__.__name__}
                )
    return failures


def _reset_sequence(engine, table_name: str) -> None:
    statement = text(
        f"SELECT setval(pg_get_serial_sequence('{table_name}', 'seq'), "
        f"COALESCE((SELECT MAX(seq) FROM {table_name}), 1), "
        f"(SELECT COUNT(*) > 0 FROM {table_name}))"
    )
    with engine.begin() as connection:
        connection.execute(statement)


def run(source: Path, target_url: str, dry_run: bool) -> int:
    if not source.is_file():
        print(f"ERROR: source database not found: {source}", file=sys.stderr)
        return 2

    print(f"Source (read-only): {source}")
    if dry_run:
        print("Dry run: reading source counts only.")
    else:
        if not target_url.startswith("postgresql"):
            print(
                "ERROR: --target must be a PostgreSQL URL (postgresql+psycopg://...).",
                file=sys.stderr,
            )
            return 2
        print(f"Target: {target_url.split('@')[-1]}")

    source_rows = {}
    for name, _table, _key, order_by in TABLES:
        try:
            source_rows[name] = _sqlite_rows(source, name, order_by)
        except sqlite3.Error as exc:
            print(f"ERROR: cannot read source table {name}: {exc}", file=sys.stderr)
            return 2
        print(f"Source {name}: {len(source_rows[name])} rows")

    if dry_run:
        return 0

    database.ensure_schema(target_url)
    engine = create_engine(target_url, pool_pre_ping=True)
    try:
        existing = set(inspect(engine).get_table_names())
        missing_tables = [name for name, *_ in TABLES if name not in existing]
        if missing_tables:
            print(f"ERROR: target schema incomplete: {', '.join(missing_tables)}", file=sys.stderr)
            return 2

        report = {"source": {}, "target_before": {}, "inserted": {}, "failures": []}
        for name, *_ in TABLES:
            report["source"][name] = len(source_rows[name])
            report["target_before"][name] = _target_count(engine, name)

        for name, table, key, order_by in TABLES:
            before = _target_count(engine, name)
            failures = _insert_rows(engine, table, source_rows[name], [key])
            inserted = _target_count(engine, name) - before
            report["inserted"][name] = inserted
            report["failures"].extend(failures)
            print(f"Inserted {inserted}/{len(source_rows[name])} rows into {name}")

        for name, _table, _key, order_by in TABLES:
            if order_by:
                _reset_sequence(engine, name)

        report["target_after"] = {name: _target_count(engine, name) for name, *_ in TABLES}

        missing = _missing_files(source_rows["assets"], source_rows["project_files"])
        if missing:
            print(f"WARNING: {len(missing)} stored file(s) referenced but missing on disk:")
            for item in missing[:20]:
                print(f"  - {item}")

        source_reports = sum(1 for row in source_rows["messages"] if row["report"])
        source_prompts = sum(1 for row in source_rows["messages"] if row["corrected_prompt"])
        with engine.connect() as connection:
            target_reports = connection.execute(
                text("SELECT COUNT(*) FROM messages WHERE report IS NOT NULL")
            ).scalar_one()
            target_prompts = connection.execute(
                text("SELECT COUNT(*) FROM messages WHERE corrected_prompt IS NOT NULL")
            ).scalar_one()
        report["reports"] = {"source": source_reports, "target": target_reports}
        report["corrected_prompts"] = {"source": source_prompts, "target": target_prompts}

        print(json.dumps(report, indent=2))

        if report["failures"]:
            print(f"MIGRATION FAILED: {len(report['failures'])} row(s) could not be copied.")
            return 1
        print("Migration complete. Source SQLite database was not modified.")
        return 0
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        default=BACKEND_DIR / ".data" / "imgqa.db",
        help="Path to the legacy SQLite database (read-only).",
    )
    parser.add_argument(
        "--target",
        default=DATABASE_URL,
        help="Target PostgreSQL URL. Defaults to DATABASE_URL.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print source counts only.")
    args = parser.parse_args()
    return run(args.source, args.target, args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
