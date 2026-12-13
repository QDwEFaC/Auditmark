"""Тест для извлечения через модель (Qwen3 через Ollama).
Запускается только с флагом AUDITMARK_GPU=1.
"""
import os
import pytest
from contracts import WorkItem
from extract import _extract_with_model

# Пропускаем тест, если не задана переменная окружения
pytestmark = pytest.mark.skipif(
    os.getenv("AUDITMARK_GPU") != "1",
    reason="Тесты моделей требуют AUDITMARK_GPU=1"
)

def test_model_extract_returns_valid_workitem():
    text = "Задача 7. Создать макет. Часы: 10. Ставка: 3000. Стоимость: 30000."
    
    items = _extract_with_model(text, "doc-model", 1)
    
    assert len(items) > 0, "Модель не вернула ни одной записи"
    
    item = items[0]
    assert item["task_number"] == "7"
    assert item["labor_hours"] == 10
    assert item["hourly_rate"] == 3000
    assert item["cost"] == 30000
    
    for key in WorkItem.__required_keys__:
        assert key in item