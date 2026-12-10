"""Числа и замечания расчетных проверок"""

from decimal import Decimal

from contracts import Finding, FindingType, Severity, WorkItem


def _number(value: int | float) -> Decimal:
    return Decimal(str(value))


def _text(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _finding(
    kind: FindingType,
    items: list[WorkItem],
    confidence: float,
    summary: str,
    recommendation: str,
    expected: str | None = None,
    actual: str | None = None,
) -> Finding:
    return {
        "finding_id": "",
        "type": kind,
        "severity": Severity.HIGH,
        "confidence": confidence,
        "summary": summary,
        "manual_review": False,
        "recommendation": recommendation,
        "expected": expected,
        "actual": actual,
        "evidence": [
            {"document_id": item["document_id"], "page": item["page"], "quote": item["quote"]}
            for item in items
        ],
    }
