"""Тест на извлечение данных из реального PDF."""
from pathlib import Path
import pytest
from contracts import Package
from extract import extract

# Путь к реальному PDF
PDF_PATH = Path(__file__).parent / "data" / "my_real_calculation.pdf"

@pytest.mark.skipif(not PDF_PATH.exists(), reason="Реальный PDF не найден в tests/data/")
def test_extract_from_real_pdf():
    # Формируем Package
    package: Package = {
        "package_id": "pdf-test",
        "documents": [{
            "document_id": "pdf-calc",
            "role": "calculation",
            "path": str(PDF_PATH),
            "pages": [{"page": 1, "text": ""}], 
        }]
    }

    # Запускаем
    items = extract(package)

    # Проверяем, что не упало и что-то нашло
    assert len(items) > 0, f"Из PDF {PDF_PATH.name} не извлечено ни одной строки"
    
    # Выводим то, что извлеклось, в консоль для отладки
    print("\n--- Извлеченные данные ---")
    for i in items[:5]:  # Выведем первые 5 строк
        print(f"Задача: {i['task_number']} | Часы: {i['labor_hours']} | Ставка: {i['hourly_rate']} | Стоимость: {i['cost']} | Цитата: {i['quote'][:50]}...")