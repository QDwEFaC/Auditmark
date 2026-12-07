"""Фикстуры приемочных тестов."""

import pytest

from helpers import SCH, load_json


@pytest.fixture
def thresholds() -> dict:
    return load_json(SCH / "thresholds.json")
