"""Запись заключения.

Пункт ТЗ: "Этап 4. Формирование заключения".
В отчете нужны перечень, тип, фрагменты, объяснение, критичность, уверенность и рекомендация ручной проверки.
JSON и CSV.
Новых проверок модуль не добавляет.

Вход JSON и CSV: list[Finding], Path. Выход: None, файл записан целиком.
Вход HTML: Path к JSON со list[Finding], Path к html. Выход: None.
"""

from __future__ import annotations

import csv
import html
import json
from pathlib import Path

from contracts import Finding

_COLUMNS = (
    "finding_id",
    "type",
    "severity",
    "confidence",
    "summary",
    "manual_review",
    "recommendation",
    "expected",
    "actual",
    "quote",
)


def write_json(findings: list[Finding], path: Path) -> None:
    """Записать список замечаний целиком. Повторное чтение дает тот же список."""
    path.write_text(
        json.dumps(findings, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def write_csv(findings: list[Finding], path: Path) -> None:
    """Записать тот же список таблицей: тип, объяснение и цитата в отдельных колонках."""
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=_COLUMNS)
        writer.writeheader()
        for finding in findings:
            writer.writerow(
                {
                    "finding_id": _cell(finding["finding_id"]),
                    "type": _cell(finding["type"]),
                    "severity": _cell(finding["severity"]),
                    "confidence": _cell(finding["confidence"]),
                    "summary": _cell(finding["summary"]),
                    "manual_review": _cell(finding["manual_review"]),
                    "recommendation": _cell(finding["recommendation"]),
                    "expected": _cell(finding["expected"]),
                    "actual": _cell(finding["actual"]),
                    "quote": _fragments(finding),
                }
            )


def write_html(findings_path: Path, html_path: Path) -> None:
    """Показать записанный JSON: тип, объяснение, критичность, уверенность и цитату."""
    findings = json.loads(findings_path.read_text(encoding="utf-8"))
    cards = "\n".join(_card(finding) for finding in findings)
    page = f"""<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <title>Замечания</title>
</head>
<body>
  <h1>Замечания</h1>
  {cards}
</body>
</html>
"""
    html_path.write_text(page, encoding="utf-8")


def _card(finding: dict) -> str:
    parts = [
        f"<h2>{_text(finding['summary'])}</h2>",
        f"<p>Тип: {_text(finding['type'])}</p>",
        f"<p>Критичность: {_text(finding['severity'])}</p>",
        f"<p>Уверенность: {_text(finding['confidence'])}</p>",
    ]
    if finding.get("recommendation"):
        parts.append(f"<p>Рекомендация: {_text(finding['recommendation'])}</p>")
    if finding.get("manual_review"):
        parts.append("<p>Нужна ручная проверка.</p>")
    for item in finding.get("evidence") or []:
        if item.get("quote"):
            parts.append(
                "<blockquote>"
                f"{_text(item['document_id'])}, страница {_text(item['page'])}: {_text(item['quote'])}"
                "</blockquote>"
            )
        elif "image_index" in item:
            parts.append(
                "<p>"
                f"{_text(item['document_id'])}, страница {_text(item['page'])}, "
                f"изображение {_text(item['image_index'])}"
                "</p>"
            )
    return "<article>\n" + "\n".join(parts) + "\n</article>"


def _fragments(finding: Finding) -> str:
    lines = []
    for item in finding["evidence"]:
        if item.get("quote"):
            lines.append(str(item["quote"]))
        elif "image_index" in item:
            lines.append(
                f"{item['document_id']}, страница {item['page']}, изображение {item['image_index']}"
            )
    return "\n".join(lines)


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _text(value: object) -> str:
    return html.escape("" if value is None else str(value))
