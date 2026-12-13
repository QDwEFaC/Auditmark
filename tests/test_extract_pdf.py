"""Тест на извлечение данных из фиксированного PDF."""
from pathlib import Path
import pytest
from contracts import Package
from extract import extract
import pdfplumber

# Путь к файлу в репозитории
PDF_PATH = Path(__file__).parent / "data" / "sample.pdf"

@pytest.mark.skipif(not PDF_PATH.exists(), reason="Файл sample.pdf не найден в tests/data/")
def test_extract_from_real_pdf():
    package: Package = {
        "package_id": "pdf-test",
        "documents": [{
            "document_id": "pdf-calc",
            "role": "calculation",
            "path": str(PDF_PATH),
            "pages": [{"page": 1, "text": ""}],
        }]
    }

    items = extract(package)
    assert len(items) > 0, "Из PDF не извлечено ни одной строки"

    # Ищем любую задачу, где есть все три числа
    valid_item = next(
        (i for i in items if not i["is_total"] and i["labor_hours"] and i["cost"]), 
        None
    )
    assert valid_item is not None, "Не найдено ни одной строки с данными"
    
    # Проверяем, что цитата входит в текст страницы
    with pdfplumber.open(str(PDF_PATH)) as pdf:
        page_text = pdf.pages[0].extract_text() or ""
    
    page_text_clean = " ".join(page_text.split())
    quote_clean = " ".join(valid_item["quote"].split())
    assert quote_clean in page_text_clean, "Цитата не входит в текст страницы"

    # Проверяем итог
    total = next((i for i in items if i["is_total"]), None)
    assert total is not None, "Не найдена строка итога"
    assert total["cost"] is not None, "У итога нет стоимости"