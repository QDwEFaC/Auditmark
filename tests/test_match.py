"""Сопоставление связывает одну работу с разными формулировками и не сливает разные смыслы."""

from contracts import Alignment
from match import match

from helpers import SCH, load_json, validate


def items_from_cases() -> list[dict]:
    cases = load_json(SCH / "examples" / "match_pairs.json")
    items = []
    for case in cases:
        items.append(case["left"])
        if case["right"] is not None:
            items.append(case["right"])
    return items


def linked(alignments: list[dict], relation: str, *item_ids: str) -> list[dict]:
    wanted = set(item_ids)
    return [
        alignment
        for alignment in alignments
        if alignment["relation"] == relation and wanted <= set(alignment["item_ids"])
    ]


def test_match_known_pairs(thresholds):
    items = items_from_cases()
    alignments = match(items)

    assert alignments
    for alignment in alignments:
        validate(alignment, Alignment)

    same = linked(alignments, "same_work", "spec-maps", "report-maps")
    assert same
    assert same[0]["score"] >= thresholds["match_same_work_min_score"]

    assert not linked(alignments, "same_work", "spec-support", "report-consult")
    assert linked(alignments, "missing_in_report", "spec-only")
