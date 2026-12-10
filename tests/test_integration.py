"""Сквозной прогон: каталог комплекта проходит все слои и попадает в отчет."""

import json

from contracts import Alignment, Finding, Package, WorkItem
from eval import compare
from pipeline import run

from helpers import CALC_TEXT, REPORT_TEXT, SPEC_TEXT, solid, validate, write_png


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

    task_ids = {
        item["task_number"]: item["item_id"]
        for item in result["work_items"]
        if item.get("task_number") == "3.2"
    }
    assert len(task_ids) >= 2
    linked = [
        alignment
        for alignment in result["alignments"]
        if alignment["relation"] == "same_work"
        and set(task_ids.values()) <= set(alignment["item_ids"])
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
