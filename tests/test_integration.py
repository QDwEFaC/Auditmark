"""Сквозной прогон: каталог комплекта проходит все слои и попадает в отчет."""

import json
from pathlib import Path

from contracts import Alignment, Finding, Package, WorkItem
from eval import compare
from pipeline import main, run

from helpers import CALC_TEXT, REPORT_TEXT, SPEC_TEXT, solid, validate, write_png

EXAMPLE = Path(__file__).resolve().parents[1] / "sch" / "examples" / "package"


def build_package(root):
    (root / "calculation.txt").write_text(CALC_TEXT, encoding="utf-8")
    (root / "specification.txt").write_text(SPEC_TEXT, encoding="utf-8")
    (root / "report.txt").write_text(REPORT_TEXT, encoding="utf-8")
    red = solid((180, 40, 40))
    write_png(root / "shot-a.png", red)
    write_png(root / "shot-b.png", red)
    manifest = {
        "package_id": "integration",
        "documents": [
            {"document_id": "calculation", "role": "calculation", "path": "calculation.txt"},
            {
                "document_id": "specification",
                "role": "specification",
                "path": "specification.txt",
            },
            {"document_id": "report", "role": "report", "path": "report.txt"},
            {"document_id": "shot-a", "role": "evidence", "path": "shot-a.png"},
            {"document_id": "shot-b", "role": "evidence", "path": "shot-b.png"},
        ],
    }
    (root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
    )


def test_package_passes_every_layer(tmp_path):
    source = tmp_path / "package"
    source.mkdir()
    out = tmp_path / "out"
    build_package(source)

    result = run(source, out)

    validate(result["package"], Package)
    for item in result["work_items"]:
        validate(item, WorkItem)
    for alignment in result["alignments"]:
        validate(alignment, Alignment)
    for finding in result["findings"]:
        validate(finding, Finding)

    task_ids = [
        item["item_id"]
        for item in result["work_items"]
        if item.get("task_number") == "3.2"
    ]
    assert len(task_ids) >= 2
    linked = [
        alignment
        for alignment in result["alignments"]
        if alignment["relation"] == "same_work"
        and set(task_ids) <= set(alignment["item_ids"])
    ]
    assert linked

    def has_money(expected: float, actual: float) -> bool:
        for finding in result["findings"]:
            if finding["type"] != "cost_not_hours_times_rate":
                continue
            if float(finding["expected"]) == expected and float(finding["actual"]) == actual:
                return True
        return False

    assert has_money(24000, 30000)
    assert has_money(10000, 15000)

    missing_quotes = "\n".join(
        piece["quote"]
        for finding in result["findings"]
        if finding["type"] == "missing_in_report"
        for piece in finding["evidence"]
    )
    assert "макеты рассылки" in missing_quotes
    assert "карту коммуникаций" not in missing_quotes

    image_groups = [
        {piece["document_id"] for piece in finding["evidence"]}
        for finding in result["findings"]
        if finding["type"] == "image_duplicate"
    ]
    assert any({"shot-a", "shot-b"} <= group for group in image_groups)

    expected = [
        {
            "finding_id": "rate-12",
            "type": "cost_not_hours_times_rate",
            "expected": "24000",
            "actual": "30000",
            "severity": "high",
            "confidence": 0.95,
            "summary": "12 часов",
            "manual_review": False,
            "evidence": [{"document_id": "calculation", "page": 1, "quote": "12"}],
        },
        {
            "finding_id": "rate-5",
            "type": "cost_not_hours_times_rate",
            "expected": "10000",
            "actual": "15000",
            "severity": "high",
            "confidence": 0.95,
            "summary": "5 часов",
            "manual_review": False,
            "evidence": [{"document_id": "calculation", "page": 1, "quote": "5"}],
        },
    ]
    summary = compare(expected, result["findings"])
    assert summary["found"] == 2
    assert summary["missed"] == 0

    report = json.loads((out / "findings.json").read_text(encoding="utf-8"))
    assert report == result["findings"]
    html = (out / "findings.html").read_text(encoding="utf-8")
    assert "30000" in html
    csv_text = (out / "findings.csv").read_text(encoding="utf-8")
    assert "cost_not_hours_times_rate" in csv_text


def test_example_package_is_the_cli_stand(tmp_path, capsys):
    main([str(EXAMPLE), str(tmp_path)])
    text = capsys.readouterr().out
    assert "Комплект: demo" in text
    assert "cost_not_hours_times_rate" in text
    assert "image_duplicate" in text
    report = json.loads((tmp_path / "findings.json").read_text(encoding="utf-8"))
    assert any(item["type"] == "cost_not_hours_times_rate" for item in report)
    assert (tmp_path / "findings.html").is_file()
    assert (tmp_path / "findings.csv").is_file()


def test_cli_passes_calc_context_from_the_package(tmp_path, monkeypatch):
    import pipeline

    source = tmp_path / "pkg"
    out = tmp_path / "out"
    source.mkdir()
    context = {"expense_scopes": [], "expense_proofs": [], "total_pairs": []}
    (source / "calc_context.json").write_text(
        json.dumps(context, ensure_ascii=False), encoding="utf-8"
    )
    seen = {}

    def fake_run(source_dir, out_dir=None, calc_context=None):
        seen["source"] = Path(source_dir)
        seen["out"] = Path(out_dir)
        seen["context"] = calc_context
        return {
            "package": {"package_id": "pkg", "documents": []},
            "work_items": [],
            "alignments": [],
            "findings": [],
        }

    monkeypatch.setattr(pipeline, "run", fake_run)
    main([str(source), str(out)])
    assert seen == {"source": source, "out": out, "context": context}


def test_pipeline_passes_calc_context(tmp_path, monkeypatch):
    import pipeline

    package = {"package_id": "context", "documents": []}
    context = {"expense_scopes": [], "expense_proofs": [], "total_pairs": []}
    received = {}

    def capture_check(items, alignments, package=None, context=None):
        received.update(package=package, context=context)
        return []

    monkeypatch.setattr(pipeline, "ingest", lambda source: package)
    monkeypatch.setattr(pipeline, "extract", lambda package: [])
    monkeypatch.setattr(pipeline, "match", lambda items: [])
    monkeypatch.setattr(pipeline, "check", capture_check)
    monkeypatch.setattr(pipeline, "check_images", lambda package: [])

    assert run(tmp_path, calc_context=context)["findings"] == []
    assert received == {"package": package, "context": context}


def _item(item_id, document_id, **fields):
    item = {
        "item_id": item_id,
        "document_id": document_id,
        "page": 1,
        "quote": item_id,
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
    item.update(fields)
    return item


def _install_package(monkeypatch, package, items):
    import pipeline

    monkeypatch.setattr(pipeline, "ingest", lambda source: package)
    monkeypatch.setattr(pipeline, "extract", lambda package: items)
    monkeypatch.setattr(pipeline, "match", lambda items: [])
    monkeypatch.setattr(pipeline, "check_images", lambda package: [])


def test_run_builds_scope_and_one_total_pair(tmp_path, monkeypatch):
    package = {
        "package_id": "auto",
        "documents": [
            {"document_id": "calculation", "role": "calculation", "path": "calculation.txt"},
            {"document_id": "expense", "role": "expense", "path": "expense.txt"},
        ],
    }
    items = [
        _item("calc-row", "calculation", title="Подготовка материалов", cost=100),
        _item("calc-total", "calculation", is_total=True, cost=100, quote="Итого: 100"),
        _item("expense-row", "expense", title="Оплата сервиса рассылок", cost=180),
        _item("expense-total", "expense", is_total=True, cost=180, quote="Итого: 180"),
    ]
    _install_package(monkeypatch, package, items)

    findings = run(tmp_path)["findings"]
    extra = [item for item in findings if item["type"] == "extra_expense"]
    totals = [
        item for item in findings
        if item["type"] == "total_mismatch"
        and float(item["expected"]) == 100
        and float(item["actual"]) == 180
    ]
    assert len(extra) == 1
    assert extra[0]["actual"] == "Оплата сервиса рассылок"
    assert len(totals) == 1


def test_several_totals_do_not_become_a_pair(tmp_path, monkeypatch):
    import pipeline

    package = {
        "package_id": "auto",
        "documents": [
            {"document_id": "calculation", "role": "calculation", "path": "calculation.txt"},
            {"document_id": "expense", "role": "expense", "path": "expense.txt"},
        ],
    }
    items = [
        _item("calc-row", "calculation", title="Подготовка материалов", cost=100),
        _item("calc-total", "calculation", is_total=True, cost=100),
        _item("expense-a", "expense", is_total=True, cost=100),
        _item("expense-b", "expense", is_total=True, cost=180),
    ]
    received = {}

    def capture_check(items, alignments, package=None, context=None):
        received["context"] = context
        return []

    _install_package(monkeypatch, package, items)
    monkeypatch.setattr(pipeline, "check", capture_check)
    run(tmp_path)
    assert received["context"]["total_pairs"] == []
    assert received["context"]["expense_scopes"][0]["calculation_item_ids"] == ["calc-row"]


# R12, R21. Автоматическая пара итогов связывает одну калькуляцию и один расход.
# Итог счета в эту пару не входит. Две калькуляции контекст не собирают.
def test_invoice_total_stays_out_of_the_built_pair(tmp_path, monkeypatch):
    import pipeline

    package = {
        "package_id": "auto",
        "documents": [
            {"document_id": "calculation", "role": "calculation", "path": "calculation.txt"},
            {"document_id": "expense", "role": "expense", "path": "expense.txt"},
            {"document_id": "bill", "role": "other", "path": "bill.txt"},
        ],
    }
    items = [
        _item("calc-total", "calculation", is_total=True, cost=100),
        _item("expense-total", "expense", is_total=True, cost=180),
        _item("bill-total", "bill", is_total=True, cost=612816.94),
    ]
    received = {}

    def capture_check(items, alignments, package=None, context=None):
        received["context"] = context
        return []

    _install_package(monkeypatch, package, items)
    monkeypatch.setattr(pipeline, "check", capture_check)
    run(tmp_path)
    pairs = received["context"]["total_pairs"]
    assert pairs == [{"expected_item_id": "calc-total", "actual_item_id": "expense-total"}]


def test_two_calculations_leave_the_context_empty(tmp_path, monkeypatch):
    import pipeline

    package = {
        "package_id": "auto",
        "documents": [
            {"document_id": "calculation-a", "role": "calculation", "path": "a.txt"},
            {"document_id": "calculation-b", "role": "calculation", "path": "b.txt"},
            {"document_id": "expense", "role": "expense", "path": "expense.txt"},
        ],
    }
    received = {}

    def capture_check(items, alignments, package=None, context=None):
        received["context"] = context
        return []

    _install_package(monkeypatch, package, [])
    monkeypatch.setattr(pipeline, "check", capture_check)
    run(tmp_path)
    assert received["context"] is None


def test_file_context_replaces_the_built_one(tmp_path, monkeypatch):
    import pipeline

    package = {
        "package_id": "auto",
        "documents": [
            {"document_id": "calculation", "role": "calculation", "path": "calculation.txt"},
            {"document_id": "expense", "role": "expense", "path": "expense.txt"},
        ],
    }
    context = {"expense_scopes": [], "expense_proofs": [], "total_pairs": []}
    (tmp_path / "calc_context.json").write_text(json.dumps(context), encoding="utf-8")
    received = {}

    def capture_check(items, alignments, package=None, context=None):
        received["context"] = context
        return []

    _install_package(
        monkeypatch,
        package,
        [_item("calc-row", "calculation", title="Подготовка материалов", cost=100)],
    )
    monkeypatch.setattr(pipeline, "check", capture_check)
    run(tmp_path)
    assert received["context"] == context
