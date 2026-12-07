"""Сравнение считает совпадение по типу и паре ожидалось/указано, а не по finding_id."""

from eval import compare

BASE = {
    "type": "cost_not_hours_times_rate",
    "severity": "high",
    "confidence": 0.95,
    "summary": "ставка",
    "manual_review": False,
    "evidence": [{"document_id": "calculation", "page": 1, "quote": "строка"}],
}


def sample(finding_id: str, expected: str, actual: str, kind: str = "cost_not_hours_times_rate"):
    return dict(BASE, finding_id=finding_id, type=kind, expected=expected, actual=actual)


def test_compare_matches_same_numbers_with_different_ids():
    expected = [sample("e1", "24000", "30000"), sample("e2", "10000", "15000")]
    actual = [sample("a2", "10000", "15000"), sample("a1", "24000", "30000")]

    summary = compare(expected, actual)

    assert summary["found"] == 2
    assert summary["missed"] == 0
    assert summary["unexpected"] == 0


def test_compare_counts_missed_and_unexpected():
    expected = [sample("e1", "24000", "30000"), sample("e2", "10000", "15000")]
    actual = [
        sample("a1", "24000", "30000"),
        sample("extra", "236000", "240000", kind="total_mismatch"),
    ]

    summary = compare(expected, actual)

    assert summary["found"] == 1
    assert summary["missed"] == 1
    assert summary["unexpected"] == 1
