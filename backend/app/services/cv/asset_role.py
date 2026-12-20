"""Asset-role classification from application metadata (M2).

Role answers "why was this asset uploaded / how does the application use it?"
It never inspects pixels, so the same image uploaded under different roles
keeps identical visual evidence while the role changes.
"""

from typing import Any

ROLE_VALUES = (
    "character_reference",
    "environment_reference",
    "mastershot",
    "production_shot",
    "document",
    "other",
    "unknown",
)

QUERY_ROLE_MAP = {
    "character": "character_reference",
    "environment": "environment_reference",
    "mastershot": "mastershot",
    "generated": "production_shot",
}

BATCH_KIND_MAP = {
    "character_reference": "character_reference",
    "environment_reference": "environment_reference",
    "mastershot_image": "mastershot",
    "screenplay_script": "document",
    "structured_script": "document",
    "character_description": "document",
    "environment_description": "document",
    "supporting_knowledge": "document",
    "mastershot_excel": "document",
    "production_shots_excel": "document",
}


def _result(
    *,
    status: str,
    role: str,
    confidence: float,
    source: str,
    evidence: dict[str, Any],
    reason: str,
) -> dict[str, Any]:
    return {
        "status": status,
        "role": role,
        "confidence": confidence,
        "source": source,
        "reason": reason,
        "visual_inference": False,
        "evidence": evidence,
        "provenance": {
            "component": "asset_role",
            "method": "context_mapping",
            "version": "1.0",
            "uses_image_pixels": False,
        },
    }


def classify(context: dict[str, Any] | None = None) -> dict[str, Any]:
    context = context if isinstance(context, dict) else {}
    source = str(context.get("source") or context.get("session_type") or "").strip().lower()
    category = str(context.get("category") or context.get("upload_category") or "").strip().lower()
    evidence = {
        "source": source or None,
        "upload_category": category or None,
        "mime_type": context.get("mime_type"),
    }

    if not category:
        return _result(
            status="unknown",
            role="unknown",
            confidence=0.0,
            source="none",
            evidence=evidence,
            reason="No explicit upload category or project metadata was available.",
        )

    if source == "query":
        role = QUERY_ROLE_MAP.get(category)
        if role:
            return _result(
                status="ok",
                role=role,
                confidence=1.0,
                source="upload_metadata",
                evidence=evidence,
                reason=f"Query session upload role '{category}' maps to '{role}'.",
            )
        return _result(
            status="ok",
            role="other",
            confidence=1.0,
            source="upload_metadata",
            evidence=evidence,
            reason=f"Query session role '{category}' is outside the role taxonomy.",
        )

    if source == "batch":
        role = BATCH_KIND_MAP.get(category)
        if role:
            return _result(
                status="ok",
                role=role,
                confidence=1.0,
                source="upload_metadata",
                evidence=evidence,
                reason=f"Batch upload kind '{category}' maps to '{role}'.",
            )
        return _result(
            status="ok",
            role="other",
            confidence=1.0,
            source="upload_metadata",
            evidence=evidence,
            reason=f"Batch upload kind '{category}' is outside the role taxonomy.",
        )

    if source == "project":
        return _result(
            status="ok",
            role="document",
            confidence=1.0,
            source="project_metadata",
            evidence=evidence,
            reason=f"Project file category '{category}' is a production document.",
        )

    return _result(
        status="unknown",
        role="unknown",
        confidence=0.0,
        source="none",
        evidence=evidence,
        reason=(
            "Context is insufficient to determine the application role "
            f"(source '{source or 'missing'}', category '{category}')."
        ),
    )
