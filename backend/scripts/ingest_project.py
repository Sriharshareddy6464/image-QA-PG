"""Build one project.v1 JSON file from a folder of project documents.

Usage:
    python scripts/ingest_project.py <folder> --out project.json

Files are classified by name and headers. Anything that cannot be classified
is reported; files are never skipped silently.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.ingest import build_project, classify_file  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path, default=Path("project.json"))
    args = parser.parse_args()

    folder: Path = args.folder
    if not folder.is_dir():
        print(f"Folder not found: {folder}", file=sys.stderr)
        return 1

    out_path = args.out.resolve()
    paths = sorted(
        path
        for path in folder.iterdir()
        if path.is_file() and path.resolve() != out_path
    )
    files = []
    unclassified: list[str] = []
    detections: list[tuple[str, str | None]] = []
    for path in paths:
        data = path.read_bytes()
        kind = classify_file(path.name, data)
        detections.append((path.name, kind))
        if kind is None:
            unclassified.append(path.name)
        files.append({"filename": path.name, "data": data})

    project = build_project(files)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(project, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"Files read: {len(files)}")
    for filename, kind in detections:
        print(f"  {filename}: {kind or 'UNCLASSIFIED'}")
    print()
    print("Counts:")
    for key in (
        "characters",
        "environments",
        "scenes",
        "master_shots",
        "production_shots",
    ):
        print(f"  {key}: {len(project[key])}")
    print(f"  gaps: {len(project['gaps'])}")
    print(f"  conflicts: {len(project['conflicts'])}")
    print()
    if project["gaps"]:
        print("Gaps:")
        for gap in project["gaps"]:
            source = gap.get("source") or {}
            where = f"{source.get('file')}"
            if source.get("sheet") is not None:
                where += f" [{source.get('sheet')}]"
            if source.get("row") is not None:
                where += f" row {source.get('row')}"
            print(f"  - {gap.get('item')} | {gap.get('field')}: {gap.get('question')} ({where})")
    else:
        print("Gaps: none")
    print()
    if project["conflicts"]:
        print("Conflicts:")
        for conflict in project["conflicts"]:
            print(
                f"  - {conflict.get('item')} | {conflict.get('field')}: "
                f"{conflict.get('values')}"
            )
    else:
        print("Conflicts: none")
    print()
    if unclassified:
        print("Could not classify:")
        for filename in unclassified:
            print(f"  - {filename}")
    else:
        print("Could not classify: none")
    print(f"\nWrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
