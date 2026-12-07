"""Прием каталога комплекта.

Пункт ТЗ: "Исходные данные" и фраза "система принимает комплект документов" из раздела "Основная задача".
Собрать пакет из заявки, калькуляции, постановки, отчета, расходов и подтверждений.
Не извлекать поля и не искать ошибки.
Владелец: тимлид.

Вход: source_dir: Path, manifest: Path | None = None.
Если manifest не передан, читается source_dir / "manifest.json" типа Manifest.
Выход: Package.
"""

from pathlib import Path

from contracts import Package


def ingest(source_dir: Path, manifest: Path | None = None) -> Package:
    raise NotImplementedError("ingest")
