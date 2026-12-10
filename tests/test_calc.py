"""Расчет сверяет часы со ставкой, итог, допуск, повтор номера и разную трудоемкость."""

from calc import check
from contracts import Finding

from helpers import SCH, load_json, validate


def work(**overrides) -> dict:
    item = {
        "item_id": "x",
        "document_id": "calculation",
        "page": 1,
        "quote": "цитата",
        "task_number": None,
        "title": None,
        "category": None,
        "deadline": None,
        "labor_hours": None,
        "hourly_rate": None,
        "cost": None,
        "result_requirements": None,
        "completed_work": None,
        "is_total": False,
        "confidence": 0.95,
    }
    item.update(overrides)
    return item


def money(findings: list[dict], kind: str, expected: float, actual: float) -> dict:
    for finding in findings:
        if finding["type"] != kind:
            continue
        if finding.get("expected") is None or finding.get("actual") is None:
            continue
        if float(finding["expected"]) == expected and float(finding["actual"]) == actual:
            return finding
    raise AssertionError(f"нет {kind}: ожидалось {expected}, в документе {actual}")


def quotes(finding: dict) -> str:
    return "\n".join(piece["quote"] for piece in finding["evidence"])


def test_hours_times_rate_and_total(thresholds):
    hours = load_json(SCH / "examples" / "hours_rate_items.json")
    total = load_json(SCH / "examples" / "total_items.json")

    rate_findings = check(hours, [])
    total_findings = check(total, [])

    for finding in rate_findings + total_findings:
        validate(finding, Finding)
        assert finding["confidence"] >= thresholds["rule_confidence"]
        assert finding["severity"] == "high"
        assert finding["evidence"]

    twelve = money(rate_findings, "cost_not_hours_times_rate", 24000, 30000)
    five = money(rate_findings, "cost_not_hours_times_rate", 10000, 15000)
    assert "30 000" in quotes(twelve) or "30000" in quotes(twelve)
    assert "15 000" in quotes(five) or "15000" in quotes(five)
    assert money(total_findings, "total_mismatch", 236000, 240000)


def test_matching_product_is_silent_inside_tolerance():
    ok = work(
        item_id="ok",
        quote="12 часов, ставка 2000, стоимость 24000.5 руб.",
        task_number="1",
        labor_hours=12,
        hourly_rate=2000,
        cost=24000.5,
    )
    findings = check([ok], [])
    assert not [item for item in findings if item["type"] == "cost_not_hours_times_rate"]


def test_product_outside_tolerance_is_reported():
    bad = work(
        item_id="bad",
        quote="12 часов, ставка 2000, стоимость 24002 руб.",
        task_number="1",
        labor_hours=12,
        hourly_rate=2000,
        cost=24002,
    )
    findings = check([bad], [])
    assert money(findings, "cost_not_hours_times_rate", 24000, 24002)


def test_duplicate_task_number():
    first = work(item_id="d1", quote="Задача 9, первая строка", task_number="9", cost=1000)
    second = work(item_id="d2", quote="Задача 9, вторая строка", task_number="9", cost=1000, page=2)
    findings = check([first, second], [])
    duplicates = [item for item in findings if item["type"] == "duplicate_item"]
    assert duplicates
    text = "\n".join(quotes(item) for item in duplicates)
    assert "первая строка" in text
    assert "вторая строка" in text


def test_labor_mismatch_uses_alignment():
    calc_item = work(
        item_id="calc-h",
        quote="В калькуляции 12 часов",
        task_number="4",
        labor_hours=12,
    )
    report_item = work(
        item_id="report-h",
        document_id="report",
        page=3,
        quote="В отчете 8 часов",
        task_number="4",
        labor_hours=8,
    )
    alignments = [
        {
            "alignment_id": "labor-4",
            "relation": "same_work",
            "item_ids": ["calc-h", "report-h"],
            "score": 0.9,
            "note": "",
            "field_mismatches": [],
        }
    ]
    findings = check([calc_item, report_item], alignments)
    labor = [item for item in findings if item["type"] == "labor_mismatch"]
    assert labor
    text = quotes(labor[0])
    assert "12 часов" in text
    assert "8 часов" in text


def test_negative_number_is_numeric_anomaly():
    findings = check([work(item_id="neg", quote="Трудоемкость: -3 часа", labor_hours=-3)], [])
    kinds = {item["type"] for item in findings}
    assert "numeric_anomaly" in kinds
    assert "cost_not_hours_times_rate" not in kinds


def test_money_tolerance_includes_boundary():
    item = work(labor_hours=3, hourly_rate=0.1, cost=1.3)
    assert check([item], []) == []


def test_total_requires_all_row_costs():
    rows = [work(item_id="known", cost=100), work(item_id="unknown")]
    total = work(item_id="total", is_total=True, cost=200)
    assert check([*rows, total], []) == []


def test_documents_have_separate_totals_and_task_numbers():
    items = [
        work(item_id="a", document_id="first", task_number="1", cost=100),
        work(item_id="a-total", document_id="first", is_total=True, cost=100),
        work(item_id="b", document_id="second", task_number="1", cost=200),
        work(item_id="b-total", document_id="second", is_total=True, cost=200),
    ]
    assert check(items, []) == []


def test_zero_rate_and_priority_of_cost_mismatch():
    item = work(hourly_rate=0, cost=100)
    findings = check([item], [])
    assert [finding["type"] for finding in findings] == ["numeric_anomaly"]

    item["labor_hours"] = 2
    findings = check([item], [])
    assert [finding["type"] for finding in findings] == ["cost_not_hours_times_rate"]


def test_labor_requires_same_work_and_deduplicates_pairs():
    items = [
        work(item_id="a", labor_hours=12),
        work(item_id="b", document_id="report", labor_hours=8),
    ]
    alignment = {
        "alignment_id": "pair",
        "relation": "uncertain",
        "item_ids": ["a", "b"],
        "score": 0.9,
        "note": "",
        "field_mismatches": [],
    }
    assert check(items, []) == []
    assert check(items, [alignment]) == []

    alignment["relation"] = "same_work"
    reversed_pair = dict(alignment, item_ids=["b", "a"])
    findings = check(items, [alignment, reversed_pair])
    assert len(findings) == 1
    assert findings[0]["type"] == "labor_mismatch"
    validate(findings[0], Finding)
