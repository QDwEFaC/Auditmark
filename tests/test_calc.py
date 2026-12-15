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


# R9. Одно и то же количество за один период не расходится между документами.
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


def expense_case(tmp_path):
    proof_path = tmp_path / "finance.pdf"
    proof_path.write_bytes(b"fixture")
    package = {
        "package_id": "period",
        "documents": [
            {"document_id": "calculation", "role": "calculation", "path": str(proof_path), "pages": []},
            {"document_id": "expense", "role": "expense", "path": str(proof_path), "pages": []},
        ],
    }
    items = [
        work(item_id="approved", task_number="1", title="Оплата сервиса"),
        work(item_id="spent", document_id="expense", task_number="1", title="Оплата сервиса"),
    ]
    context = {"expense_scopes": [], "expense_proofs": [], "total_pairs": []}
    return items, package, context


def test_expense_checks_cover_three_types(tmp_path):
    from contracts import CalcContext

    items, package, context = expense_case(tmp_path)
    items[1]["title"] = "Оплата подписки"
    items.append(work(item_id="extra", document_id="expense", task_number="2", title="Доставка"))
    context["expense_scopes"] = [{"expense_document_id": "expense", "calculation_item_ids": ["approved"]}]
    context["expense_proofs"] = [{"expense_item_id": "spent", "evidence": []}]
    validate(context, CalcContext)

    findings = check(items, [], package, context)

    assert {finding["type"] for finding in findings} == {
        "expense_name_mismatch", "extra_expense", "expense_without_proof",
    }
    assert len({finding["finding_id"] for finding in findings}) == 3
    for finding in findings:
        validate(finding, Finding)
        assert finding["evidence"]
    mismatch = next(f for f in findings if f["type"] == "expense_name_mismatch")
    assert mismatch["expected"] == "Оплата сервиса"
    assert mismatch["actual"] == "Оплата подписки"
    assert mismatch["manual_review"] is True


def test_unknown_links_do_not_mean_missing_proof_or_extra_expense(tmp_path):
    items, package, context = expense_case(tmp_path)
    items[1]["title"] = "Другая услуга"
    assert check(items, [], package, context) == []


def test_expense_title_matches_after_normalization_and_renumbering(tmp_path):
    items, package, context = expense_case(tmp_path)
    items[1].update(title="ОПЛАТА  СЕРВИСА.", task_number="7")
    context["expense_scopes"] = [{"expense_document_id": "expense", "calculation_item_ids": ["approved"]}]
    assert check(items, [], package, context) == []


def test_proof_can_be_a_page_inside_the_expense_document(tmp_path):
    items, package, context = expense_case(tmp_path)
    context["expense_proofs"] = [{
        "expense_item_id": "spent",
        "evidence": [{"document_id": "expense", "page": 12, "quote": "Счет на оплату"}],
    }]
    assert check(items, [], package, context) == []


def test_missing_proof_file_is_reported(tmp_path):
    items, package, context = expense_case(tmp_path)
    package["documents"].append({
        "document_id": "receipt", "role": "evidence", "path": str(tmp_path / "missing.pdf"), "pages": [],
    })
    context["expense_proofs"] = [{
        "expense_item_id": "spent",
        "evidence": [{"document_id": "receipt", "page": 1, "quote": "Счет"}],
    }]
    findings = check(items, [], package, context)
    assert [finding["type"] for finding in findings] == ["expense_without_proof"]


# R3. Строка без часов и ставки не проверяется как произведение.
def test_tax_amounts_without_hours_are_not_a_rate_error():
    item = work(item_id="gross", cost=180000, quote="150 000 без НДС, НДС 30 000, всего 180 000")
    assert check([item], []) == []


# R11. Суммы одного основания дальше одного рубля расходятся.
def test_same_expense_beyond_one_ruble_is_a_mismatch(tmp_path):
    _, package, context = expense_case(tmp_path)
    package["documents"].append(
        {"document_id": "proof", "role": "evidence", "path": package["documents"][0]["path"], "pages": []}
    )
    items = [
        work(item_id="table", document_id="expense", is_total=True, cost=175000, quote="Таблица: 175000"),
        work(item_id="invoice", document_id="proof", is_total=True, cost=180000, quote="Счет: 180000"),
    ]
    context["total_pairs"] = [{"expected_item_id": "table", "actual_item_id": "invoice"}]
    assert money(check(items, [], package, context), "total_mismatch", 175000, 180000)


# R12. Счет заказчику сверяется с суммой к оплате по акту.
def test_customer_invoice_is_compared_with_the_act_payable(tmp_path):
    _, package, context = expense_case(tmp_path)
    path = package["documents"][0]["path"]
    package["documents"].extend([
        {"document_id": "act", "role": "evidence", "path": path, "pages": []},
        {"document_id": "bill", "role": "evidence", "path": path, "pages": []},
    ])
    items = [
        work(item_id="act", document_id="act", is_total=True, cost=596500, quote="К оплате: 596500"),
        work(item_id="bill", document_id="bill", is_total=True, cost=612816.94, quote="Счет: 612816.94"),
    ]
    context["total_pairs"] = [{"expected_item_id": "act", "actual_item_id": "bill"}]
    assert money(check(items, [], package, context), "total_mismatch", 596500, 612816.94)


# R15. Написанный процент проверяется умножением.
def test_stated_percent_is_checked_as_a_product():
    item = work(
        item_id="profit",
        labor_hours=346259.91,
        hourly_rate=0.05,
        cost=17156.76,
        quote="прибыль (5%) 17156.76",
    )
    assert money(check([item], []), "cost_not_hours_times_rate", 17312.9955, 17156.76)


# R20. Превышение факта над калькуляцией само по себе не является ошибкой итога.
def test_higher_actual_total_without_a_pair_is_not_a_mismatch():
    items = [
        work(item_id="calc-row", document_id="calculation", cost=100),
        work(item_id="calc-total", document_id="calculation", is_total=True, cost=100),
        work(item_id="fact-row", document_id="expense", cost=180),
        work(item_id="fact-total", document_id="expense", is_total=True, cost=180),
    ]
    assert [item["type"] for item in check(items, []) if item["type"] == "total_mismatch"] == []


def test_explicit_total_pairs_and_tolerance(tmp_path):
    items, package, context = expense_case(tmp_path)
    items = [
        work(item_id="planned", is_total=True, cost=100),
        work(item_id="reported", document_id="expense", is_total=True, cost=102),
    ]
    assert check(items, [], package, context) == []
    pair = {"expected_item_id": "planned", "actual_item_id": "reported"}
    context["total_pairs"] = [pair, pair]
    findings = check(items, [], package, context)
    assert len(findings) == 1
    assert money(findings, "total_mismatch", 100, 102)
    assert len(findings[0]["evidence"]) == 2
    items[1]["cost"] = 101
    assert check(items, [], package, context) == []


def test_incorrect_context_is_not_a_document_finding(tmp_path):
    import pytest

    items, package, context = expense_case(tmp_path)
    context["expense_proofs"] = [{"expense_item_id": "unknown", "evidence": []}]
    with pytest.raises(ValueError, match="Не найдена строка"):
        check(items, [], package, context)
    with pytest.raises(ValueError, match="нужен пакет"):
        check(items, [], context=context)


def test_empty_approved_scope_means_no_expenses_were_approved(tmp_path):
    items, package, context = expense_case(tmp_path)
    context["expense_scopes"] = [{"expense_document_id": "expense", "calculation_item_ids": []}]
    findings = check(items, [], package, context)
    assert [finding["type"] for finding in findings] == ["extra_expense"]


def test_incomplete_title_does_not_create_an_extra_expense(tmp_path):
    items, package, context = expense_case(tmp_path)
    items[1]["title"] = None
    context["expense_scopes"] = [{"expense_document_id": "expense", "calculation_item_ids": ["approved"]}]
    assert check(items, [], package, context) == []


# R5. Правило: несколько итогов одного документа не сверяются с суммой всех его строк.
# Пункт ТЗ: "Этап 3. Проверка расчетов", пункт "правильность итоговых сумм", и пример "итоговая сумма не совпадает с суммой отдельных позиций". Итог относится к своим позициям. Суммы вложений в эту сверку не входят.
# Ожидание: total_mismatch не выпускается. Документ с одним итогом по-прежнему сверяется старыми тестами.
def test_several_totals_in_one_document_are_not_one_sum():
    items = [
        work(item_id="row", cost=100, quote="Строка 100"),
        work(item_id="nested", cost=50, quote="Вложение 50"),
        work(item_id="total-table", is_total=True, cost=100, quote="Итого с НДС: 100"),
        work(item_id="total-nested", is_total=True, cost=180, quote="Всего к оплате: 180"),
    ]
    findings = check(items, [])
    assert [finding["type"] for finding in findings if finding["type"] == "total_mismatch"] == []


def test_total_mismatch_replaces_total_anomaly_only():
    row = work(item_id="row", cost=-100, quote="Строка: -100")
    total = work(item_id="total", is_total=True, cost=-10, quote="Итого: -10")
    findings = check([row, total], [])
    anomalies = [finding for finding in findings if finding["type"] == "numeric_anomaly"]
    assert len(anomalies) == 1
    assert anomalies[0]["evidence"][0]["quote"] == row["quote"]
    assert money(findings, "total_mismatch", -100, -10)
    assert len(findings) == 2
    assert [finding["type"] for finding in check([total], [])] == ["numeric_anomaly"]


def test_total_pair_mismatch_replaces_total_anomaly(tmp_path):
    _, package, context = expense_case(tmp_path)
    items = [
        work(item_id="planned", is_total=True, cost=100, quote="Итого: 100"),
        work(item_id="reported", document_id="expense", is_total=True, cost=-10, quote="Итого: -10"),
    ]
    context["total_pairs"] = [{"expected_item_id": "planned", "actual_item_id": "reported"}]
    findings = check(items, [], package, context)
    assert len(findings) == 1
    assert money(findings, "total_mismatch", 100, -10)
