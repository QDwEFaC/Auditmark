"""Запись заключения.

Пункт ТЗ: "Этап 4. Формирование заключения".
В отчете нужны перечень, тип, фрагменты, объяснение, критичность, уверенность и рекомендация ручной проверки.
JSON и CSV пишет Сергей. HTML по уже записанному JSON пишет Дмитрий.
Новых проверок модуль не добавляет.

Вход JSON и CSV: list[Finding], Path. Выход: None, файл записан целиком.
Вход HTML: Path к JSON со list[Finding], Path к html. Выход: None.
"""

from pathlib import Path

from contracts import Finding


def write_json(findings: list[Finding], path: Path) -> None:
    raise NotImplementedError("report.json")


def write_csv(findings: list[Finding], path: Path) -> None:
    raise NotImplementedError("report.csv")


def write_html(findings_path: Path, html_path: Path) -> None:
    raise NotImplementedError("report.html")
