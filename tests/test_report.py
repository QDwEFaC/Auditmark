"""Отчет сохраняет несоответствие в JSON, CSV и HTML вместе с цитатой."""

import csv
import json

from contracts import Finding
from report import write_csv, write_html, write_json

from helpers import validate

FINDING = {
    "finding_id": "demo-1",
    "type": "cost_not_hours_times_rate",
    "severity": "high",
    "confidence": 0.95,
    "summary": "12 часов стоят 24000 руб., указано 30000 руб.",
    "manual_review": False,
    "recommendation": "Пересчитать строку.",
    "expected": "24000",
    "actual": "30000",
    "evidence": [
        {
            "document_id": "calculation",
            "page": 1,
            "quote": "стоимость 30000 руб.",
        }
    ],
}


def test_write_json_roundtrip(tmp_path):
    path = tmp_path / "findings.json"
    write_json([FINDING], path)
    loaded = json.loads(path.read_text(encoding="utf-8"))
    assert loaded == [FINDING]
    validate(loaded[0], Finding)


def test_write_csv_has_type_summary_and_quote(tmp_path):
    path = tmp_path / "findings.csv"
    write_csv([FINDING], path)
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1
    row = {key.strip(): value for key, value in rows[0].items()}
    assert row["type"] == "cost_not_hours_times_rate"
    assert "24000" in row["summary"]
    assert "30000" in row["quote"]


def test_write_html_shows_explanation_and_quote(tmp_path):
    source = tmp_path / "findings.json"
    source.write_text(json.dumps([FINDING], ensure_ascii=False), encoding="utf-8")
    target = tmp_path / "findings.html"
    write_html(source, target)
    html = target.read_text(encoding="utf-8")
    assert "12 часов стоят 24000" in html
    assert "стоимость 30000 руб." in html
    assert "high" in html
    assert "0.95" in html
