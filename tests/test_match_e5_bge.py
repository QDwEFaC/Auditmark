import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiments.match.e5_bge import run


def work(item_id, document_id, title, **extra):
    return {
        "item_id": item_id,
        "document_id": document_id,
        "title": title,
        **extra,
    }


def alignment(relation, *item_ids, score=0.4):
    return {
        "alignment_id": "test-1",
        "relation": relation,
        "item_ids": list(item_ids),
        "score": score,
        "note": "",
        "field_mismatches": [],
    }


def test_same_work_from_e5_is_kept():
    calls = []
    items = [
        work("spec-1", "specification", "Подготовить отчёт"),
        work("report-1", "report", "Отчёт подготовлен"),
    ]

    def fake_e5(items, limits):
        return [
            alignment("same_work", "spec-1", "report-1", score=0.95),
        ]

    def fake_bge(items, limits):
        calls.append(items)
        return []

    result = run(
        items,
        {},
        e5_runner=fake_e5,
        bge_runner=fake_bge,
    )

    assert result[0]["relation"] == "same_work"
    assert calls == []


def test_uncertain_pair_is_sent_to_bge():
    calls = []
    items = [
        work("spec-1", "specification", "Подготовить отчёт"),
        work("report-1", "report", "Отчёт отменён"),
    ]

    def fake_e5(items, limits):
        return [
            alignment("uncertain", "spec-1", "report-1", score=0.70),
        ]

    def fake_bge(items, limits):
        calls.append([item["item_id"] for item in items])
        return [
            alignment("same_work", "spec-1", "report-1", score=0.91),
        ]

    result = run(
        items,
        {},
        e5_runner=fake_e5,
        bge_runner=fake_bge,
    )

    assert calls == [["spec-1", "report-1"]]
    assert result[0]["relation"] == "same_work"


def test_pair_without_e5_alignment_is_sent_to_bge():
    items = [
        work(
            "spec-1",
            "specification",
            "Техническая поддержка кабинета",
        ),
        work(
            "report-1",
            "report",
            "Консультация на выставке",
        ),
    ]
    calls = []

    def fake_e5(items, limits):
        return []

    def fake_bge(items, limits):
        calls.append([item["item_id"] for item in items])
        return [
            alignment("uncertain", "spec-1", "report-1", score=0.4),
        ]

    result = run(
        items,
        {},
        e5_runner=fake_e5,
        bge_runner=fake_bge,
    )

    assert calls == [["spec-1", "report-1"]]
    assert result[0]["relation"] == "uncertain"


def test_structural_results_are_not_sent_to_bge():
    items = [
        work("spec-1", "specification", "Подготовить отчёт"),
    ]
    calls = []

    def fake_e5(items, limits):
        return [
            alignment("missing_in_report", "spec-1", score=0.8),
        ]

    def fake_bge(items, limits):
        calls.append(items)
        return []

    result = run(
        items,
        {},
        e5_runner=fake_e5,
        bge_runner=fake_bge,
    )

    assert result[0]["relation"] == "missing_in_report"
    assert calls == []


def test_bge_fallback_when_e5_returns_no_alignment():
    items = [
        work("spec-1", "specification", "Подготовить отчёт"),
        work("report-1", "report", "Отчёт подготовлен"),
    ]

    result = run(
        items,
        {},
        e5_runner=lambda *_: [],
        bge_runner=lambda *_: [],
    )

    assert result[0]["relation"] == "uncertain"