"""Load and search the bundled film knowledge data without network access."""

from __future__ import annotations

import difflib
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent / "data"
TOPICS = (
    "aspect_ratios", "shot_sizes", "camera_angles", "camera_movements", "lenses_focus",
    "composition", "lighting", "colour_grading", "visual_styles", "film_genres_movements",
    "editing_transitions", "continuity", "production_terms", "script_formats", "ai_image_errors",
)
REQUIRED_FIELDS = {
    "id", "name", "aliases", "definition", "category", "how_to_recognise",
    "prompt_terms", "conflicts_with", "visible_in_still", "source", "status",
}


def _norm(value: str) -> str:
    value = unicodedata.normalize("NFKD", str(value)).casefold()
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = value.replace("_", " ")
    value = re.sub(r"[.]+", "", value)
    value = re.sub(r"[^\w+:/ -]", " ", value, flags=re.UNICODE)
    return " ".join(value.split()).strip()


def _read_data(data_dir: str | Path | None = None) -> tuple[list[dict[str, Any]], dict[str, list[str]], dict[str, str]]:
    directory = Path(data_dir) if data_dir is not None else DATA_DIR
    entries: list[dict[str, Any]] = []
    ambiguities: dict[str, list[str]] = {}
    draft_aliases: dict[str, str] = {}
    files = sorted(directory.glob("*.json"))
    if not files:
        raise ValueError(f"no knowledge JSON files found in {directory}")
    seen_topics: set[str] = set()
    for path in files:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"cannot load {path.name}: {exc}") from exc
        topic = payload.get("topic")
        if topic not in TOPICS or topic in seen_topics:
            raise ValueError(f"unknown or duplicate topic in {path.name}: {topic!r}")
        seen_topics.add(topic)
        for key, ids in payload.get("ambiguities", {}).items():
            normalized = _norm(key)
            if normalized in ambiguities:
                raise ValueError(f"duplicate ambiguity declaration: {key}")
            ambiguities[normalized] = list(ids)
        for alias, ident in payload.get("draft_aliases", {}).items():
            normalized = _norm(alias)
            if normalized in draft_aliases:
                raise ValueError(f"duplicate draft alias suggestion: {alias}")
            draft_aliases[normalized] = ident
        if not isinstance(payload.get("entries"), list):
            raise ValueError(f"entries must be a list in {path.name}")
        for entry in payload["entries"]:
            if not isinstance(entry, dict):
                raise ValueError(f"entry must be an object in {path.name}")
            entries.append({**entry, "topic": topic})
    if seen_topics != set(TOPICS):
        raise ValueError(f"missing topics: {', '.join(sorted(set(TOPICS) - seen_topics))}")
    return entries, ambiguities, draft_aliases


def _index(entries: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    index: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        for value in [entry["name"], *entry["aliases"]]:
            key = _norm(value)
            bucket = index.setdefault(key, [])
            if all(item["id"] != entry["id"] for item in bucket):
                bucket.append(entry)
    return index


def validate_library(data_dir: str | Path | None = None) -> bool:
    entries, ambiguities, draft_aliases = _read_data(data_dir)
    ids = [entry.get("id") for entry in entries]
    if any(not isinstance(item, str) or not item.strip() for item in ids) or len(ids) != len(set(ids)):
        raise ValueError("entry IDs must be nonempty and globally unique")
    known_ids = set(ids)
    if set(draft_aliases.values()) - known_ids:
        raise ValueError("draft alias suggestions must point to known entry IDs")
    for entry in entries:
        missing = REQUIRED_FIELDS - entry.keys()
        if missing:
            raise ValueError(f"{entry['id']} missing fields: {', '.join(sorted(missing))}")
        for field in ("id", "name", "definition", "category", "how_to_recognise"):
            if not isinstance(entry[field], str) or not entry[field].strip():
                raise ValueError(f"{entry['id']} has an empty or invalid {field}")
        if not isinstance(entry["aliases"], list) or not all(isinstance(a, str) and a for a in entry["aliases"]):
            raise ValueError(f"{entry['id']} aliases must be nonempty strings")
        if (not isinstance(entry["prompt_terms"], list) or not entry["prompt_terms"]
                or not all(isinstance(term, str) and term.strip() for term in entry["prompt_terms"])
                or not isinstance(entry["conflicts_with"], list)):
            raise ValueError(f"{entry['id']} prompt_terms and conflicts_with must be lists")
        if not isinstance(entry["visible_in_still"], bool):
            raise ValueError(f"{entry['id']} visible_in_still must be boolean")
        if entry["status"] not in {"checked", "draft"}:
            raise ValueError(f"{entry['id']} has invalid status")
        if entry["status"] == "checked" and not entry["source"]:
            raise ValueError(f"checked entry {entry['id']} needs a recorded source")
        missing_links = set(entry["conflicts_with"]) - known_ids
        if missing_links:
            raise ValueError(f"{entry['id']} has invalid conflicts_with links: {sorted(missing_links)}")
        if entry["id"] in entry["conflicts_with"]:
            raise ValueError(f"{entry['id']} cannot conflict with itself")
    index = _index(entries)
    for alias, matches in index.items():
        if len(matches) > 1:
            declared = set(ambiguities.get(alias, []))
            actual = {entry["id"] for entry in matches}
            if declared != actual:
                raise ValueError(f"alias collision {alias!r} is not declared exactly: {sorted(actual)}")
    for alias, declared in ambiguities.items():
        actual = {entry["id"] for entry in index.get(alias, [])}
        if actual != set(declared) or len(actual) < 2:
            raise ValueError(f"invalid ambiguity declaration for {alias!r}: {sorted(actual)}")
    return True


def load_library(data_dir: str | Path | None = None) -> list[dict[str, Any]]:
    """Load every topic and validate its schema, links, and alias namespace."""
    validate_library(data_dir)
    return _read_data(data_dir)[0]


def search(query: str, *, library: list[dict[str, Any]] | None = None, limit: int = 5) -> dict[str, Any]:
    """Find exact names/aliases, or return ranked suggestions without guessing."""
    if not isinstance(query, str) or not query.strip():
        return {"query": query, "results": [], "suggestions": [], "ambiguous": False}
    if library is None:
        entries, _, draft_aliases = _read_data()
        by_id = {entry["id"]: entry for entry in entries}
    else:
        entries, draft_aliases = library, {}
        by_id = {entry["id"]: entry for entry in entries}
    index = _index(entries)
    key = _norm(query)
    exact = index.get(key, [])
    if exact:
        return {"query": query, "results": exact, "suggestions": [], "ambiguous": len(exact) > 1}
    if key in draft_aliases:
        return {"query": query, "results": [], "suggestions": [by_id[draft_aliases[key]]],
                "ambiguous": False, "draft_suggestion": True}
    ranked = difflib.get_close_matches(key, list(index), n=max(limit, 1), cutoff=0.64)
    suggestions = [index[item][0] for item in ranked[:limit]]
    return {"query": query, "results": [], "suggestions": suggestions,
            "ambiguous": False, "draft_suggestion": False}


def aspect_ratio_for(width: int, height: int, *, max_relative_difference: float = 0.02) -> dict[str, Any]:
    """Find the closest known display ratio; report absolute difference, never round to exact."""
    if not isinstance(width, int) or not isinstance(height, int) or width <= 0 or height <= 0:
        raise ValueError("width and height must be positive integers")
    if max_relative_difference < 0:
        raise ValueError("max_relative_difference must be nonnegative")
    value = width / height
    known = [entry for entry in load_library()
             if entry["topic"] == "aspect_ratios" and isinstance(entry.get("decimal"), (int, float))]
    nearest = min(known, key=lambda entry: abs(value - float(entry["decimal"])))
    difference = abs(value - float(nearest["decimal"]))
    relative = difference / float(nearest["decimal"])
    if relative > max_relative_difference:
        return {"name": "custom", "ratio": value, "difference": None,
                "relative_difference": None, "exact": False, "nearest": nearest["name"],
                "nearest_difference": difference}
    return {"name": nearest["name"], "ratio": value, "difference": difference,
            "relative_difference": relative, "exact": difference < 1e-9}
