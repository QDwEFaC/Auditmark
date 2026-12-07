"""Тесты этого каталога запускаются только на машине с видеокартой."""

import os

import pytest


def pytest_collection_modifyitems(config, items):
    if os.environ.get("AUDITMARK_GPU") == "1":
        return
    skip = pytest.mark.skip(
        reason="Тест большой модели. Запуск: AUDITMARK_GPU=1 uv run pytest tests/models"
    )
    for item in items:
        if "/models/" in item.nodeid.replace("\\", "/"):
            item.add_marker(skip)
