from typing import Literal

from pydantic import BaseModel, Field

CheckCategory = Literal["character", "environment", "composition", "prompt", "other"]
CheckStatus = Literal["pass", "partial", "failed", "inconclusive"]
Severity = Literal["low", "medium", "high", "none"]
ReferenceSource = Literal["character", "environment", "mastershot", "prompt"]


class RequirementItem(BaseModel):
    area: str
    requirement: str
    source: ReferenceSource


class ExtractedRequirements(BaseModel):
    summary: str
    requirements: list[RequirementItem]


class QACheck(BaseModel):
    category: CheckCategory
    item: str
    status: CheckStatus
    severity: Severity = "none"
    expected: str
    observed: str
    explanation: str


class QAReport(BaseModel):
    status: Literal["pass", "needs_revision"]
    summary: str
    score: None = None
    checks: list[QACheck]
    correction_strategy: list[str]
    corrected_prompt: str = Field(min_length=1)


EXTRACTION_RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "summary": {"type": "STRING"},
        "requirements": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "area": {"type": "STRING"},
                    "requirement": {"type": "STRING"},
                    "source": {
                        "type": "STRING",
                        "enum": ["character", "environment", "mastershot", "prompt"],
                    },
                },
                "required": ["area", "requirement", "source"],
            },
        },
    },
    "required": ["summary", "requirements"],
}

QA_RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "status": {"type": "STRING", "enum": ["pass", "needs_revision"]},
        "summary": {"type": "STRING"},
        "checks": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "category": {
                        "type": "STRING",
                        "enum": ["character", "environment", "composition", "prompt", "other"],
                    },
                    "item": {"type": "STRING"},
                    "status": {
                        "type": "STRING",
                        "enum": ["pass", "partial", "failed", "inconclusive"],
                    },
                    "severity": {
                        "type": "STRING",
                        "enum": ["low", "medium", "high", "none"],
                    },
                    "expected": {"type": "STRING"},
                    "observed": {"type": "STRING"},
                    "explanation": {"type": "STRING"},
                },
                "required": [
                    "category",
                    "item",
                    "status",
                    "severity",
                    "expected",
                    "observed",
                    "explanation",
                ],
            },
        },
        "correction_strategy": {"type": "ARRAY", "items": {"type": "STRING"}},
        "corrected_prompt": {"type": "STRING"},
    },
    "required": ["status", "summary", "checks", "correction_strategy", "corrected_prompt"],
}
