"""Отчет сохраняет замечания в JSON, CSV и HTML вместе с основанием."""

import csv
import json

from contracts import Finding
from report import write_csv, write_html, write_json

from helpers import validate

TEXT = {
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
        },
        {
            "document_id": "calculation",
            "page": 1,
            "quote": "Трудоемкость: 12 часов.",
        },
    ],
}

IMAGE = {
    "finding_id": "demo-image",
    "type": "image_duplicate",
    "severity": "low",
    "confidence": 0.95,
    "summary": "Один и тот же файл подтверждения использован дважды.",
    "manual_review": True,
    "recommendation": None,
    "expected": None,
    "actual": None,
    "evidence": [
        {"document_id": "act", "page": 2, "image_index": 1},
        {"document_id": "invoice", "page": 1, "image_index": 3},
    ],
}

FINDINGS = [TEXT, IMAGE]


def test_write_json_roundtrip(tmp_path):
    path = tmp_path / "findings.json"
    write_json(FINDINGS, path)
    loaded = json.loads(path.read_text(encoding="utf-8"))
    assert loaded == FINDINGS
    for finding in loaded:
        validate(finding, Finding)


def test_write_csv_has_fields_and_basis(tmp_path):
    path = tmp_path / "findings.csv"
    write_csv(FINDINGS, path)
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 2
    text, image = ({key.strip(): value for key, value in row.items()} for row in rows)

    assert text["type"] == "cost_not_hours_times_rate"
    assert text["severity"] == "high"
    assert text["confidence"] == "0.95"
    assert "24000" in text["summary"]
    assert text["recommendation"] == "Пересчитать строку."
    assert text["manual_review"] == "false"
    assert text["expected"] == "24000"
    assert text["actual"] == "30000"
    assert "стоимость 30000 руб." in text["quote"]
    assert "Трудоемкость: 12 часов." in text["quote"]

    assert image["type"] == "image_duplicate"
    assert image["severity"] == "low"
    assert image["confidence"] == "0.95"
    assert image["manual_review"] == "true"
    assert image["recommendation"] == ""
    assert image["expected"] == ""
    assert image["actual"] == ""
    assert "act, страница 2, изображение 1" in image["quote"]
    assert "invoice, страница 1, изображение 3" in image["quote"]
    assert "стоимость 30000 руб." not in image["quote"]


def test_write_html_shows_text_and_image_basis(tmp_path):
    source = tmp_path / "findings.json"
    write_json(FINDINGS, source)
    target = tmp_path / "findings.html"
    write_html(source, target)
    page = target.read_text(encoding="utf-8")
    text, image = _articles(page)

    assert "cost_not_hours_times_rate" in text
    assert "12 часов стоят 24000" in text
    assert "стоимость 30000 руб." in text
    assert "Трудоемкость: 12 часов." in text
    assert "calculation" in text
    assert "high" in text
    assert "0.95" in text
    assert "Пересчитать строку." in text
    assert "Нужна ручная проверка." not in text

    assert "image_duplicate" in image
    assert "Один и тот же файл подтверждения" in image
    assert "act" in image
    assert "страница 2" in image
    assert "изображение 1" in image
    assert "invoice" in image
    assert "страница 1" in image
    assert "изображение 3" in image
    assert "low" in image
    assert "0.95" in image
    assert "Нужна ручная проверка." in image
    assert "стоимость 30000 руб." not in image
    assert "None" not in page


def _articles(page: str) -> tuple[str, str]:
    parts = [part for part in page.split("<article>") if "</article>" in part]
    assert len(parts) == 2
    return parts[0], parts[1]
