"""Прием каталога комплекта.

Пункт ТЗ: "Исходные данные" и фраза "система принимает комплект документов" из раздела "Основная задача".
Собрать пакет из заявки, калькуляции, постановки, отчета, расходов и подтверждений.
Не извлекать поля и не искать ошибки.
Владелец: тимлид.

Вход: source_dir: Path, manifest: Path | None = None.
Если manifest не передан, читается source_dir / "manifest.json" типа Manifest.
Выход: Package.
"""

from __future__ import annotations

import json
from pathlib import Path

from contracts import Document, Manifest, Package, Page

_TEXT_SUFFIXES = {".txt", ".md", ".csv"}
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"}


def ingest(source_dir: Path, manifest: Path | None = None) -> Package:
    """Принять каталог комплекта и собрать из него пакет. (Основная задача)"""
    source_dir = Path(source_dir)
    loaded = _read_manifest(source_dir, manifest)
    documents = [
        _read_document(source_dir, item["document_id"], item["role"], item["path"])
        for item in loaded["documents"]
    ]
    return {"package_id": loaded["package_id"], "documents": documents}


def _read_manifest(source_dir: Path, manifest: Path | None) -> Manifest:
    """Прочитать состав комплекта из манифеста. (Исходные данные)"""
    path = source_dir / "manifest.json" if manifest is None else Path(manifest)
    if not path.is_file():
        raise FileNotFoundError(path)
    return json.loads(path.read_text(encoding="utf-8"))


def _read_document(source_dir: Path, document_id: str, role: str, raw_path: str) -> Document:
    """Перенести один файл манифеста в документ со страницами. (Исходные данные)"""
    path = _document_file(source_dir, raw_path)
    return {
        "document_id": document_id,
        "role": role,
        "path": str(path),
        "pages": _read_pages(path),
    }


def _document_file(source_dir: Path, raw_path: str) -> Path:
    """Найти файл документа по пути из манифеста. (Исходные данные)"""
    path = Path(raw_path)
    if not path.is_absolute():
        path = source_dir / path
    if not path.is_file():
        raise FileNotFoundError(path)
    return path.resolve()


def _read_pages(path: Path) -> list[Page]:
    """Положить текст файла на страницу. У изображения текст пустой. (Исходные данные)"""
    suffix = path.suffix.lower()
    if suffix in _IMAGE_SUFFIXES:
        return [{"page": 1, "text": ""}]
    if suffix in _TEXT_SUFFIXES:
        return [{"page": 1, "text": path.read_text(encoding="utf-8")}]
    return [{"page": 1, "text": ""}]
