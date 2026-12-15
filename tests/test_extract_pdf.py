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


def _pdf_package(role: str) -> Package:
    return {
        "package_id": "pdf-role",
        "documents": [{
            "document_id": "doc",
            "role": role,
            "path": str(PDF_PATH),
            "pages": [{"page": 1, "text": ""}],
        }],
    }


# Правило: подтверждающий файл не дает перечень работ.
# Пункт ТЗ: "Этап 1. Извлечение информации" достает поля задачи. "Этап 2. Сопоставление документов" сопоставляет заявку, калькуляцию, постановку и итоговый отчет. Акт и счет в "Исходных данных" перечислены как подтверждающие материалы.
# Ожидание: PDF с ролью evidence возвращает пустой список WorkItem.
@pytest.mark.skipif(not PDF_PATH.exists(), reason="Файл sample.pdf не найден в tests/data/")
def test_evidence_pdf_yields_no_work_items():
    assert extract(_pdf_package("evidence")) == []


# R3. Правило: количество и цена в таблице расходов не записываются как трудоемкость и стоимость часа.
# Пункт ТЗ: "Этап 1. Извлечение информации" разделяет трудоемкость, стоимость часа и стоимость работы. "Дополнительные направления. Проверка расходов" говорит о наименованиях и подтверждающих документах.
# Ожидание: у строк есть стоимость, labor_hours и hourly_rate пустые.
@pytest.mark.skipif(not PDF_PATH.exists(), reason="Файл sample.pdf не найден в tests/data/")
def test_expense_pdf_does_not_turn_quantity_and_price_into_hours():
    items = extract(_pdf_package("expense"))
    assert any(item["cost"] is not None for item in items)
    for item in items:
        assert item["labor_hours"] is None
        assert item["hourly_rate"] is None


# R1. Правило: у строки одна цитата, и это текст самой строки.
# Пункт ТЗ: "Этап 4. Формирование заключения" требует перейти к исходному фрагменту. "Требования к решению" требуют, чтобы человек мог проверить основание замечания.
# Ожидание: цитата остается текстом своей строки. В ней нет чужих строк страницы "Идентификатор Соглашения" и "генерального директора".
@pytest.mark.skipif(not PDF_PATH.exists(), reason="Файл sample.pdf не найден в tests/data/")
def test_pdf_quote_is_the_row_not_a_longer_line_on_the_page():
    items = extract(_pdf_package("calculation"))
    assert items
    for item in items:
        quote = item["quote"] or ""
        assert "Идентификатор Соглашения" not in quote
        assert "генерального директора" not in quote.lower()


FINANCE_PDF = Path(
    "input/drive-download-20261130T084228Z-1-001/Договор 1/С ошибками/Финансовый отчет_CRM за ноябрь.pdf"
)


# R2, R4. Правило: номер колонки, склейка соседних чисел и итог вложения не становятся трудоемкостью, ставкой и итогом файла.
# Пункт ТЗ: "Этап 1. Извлечение информации" извлекает трудоемкость, стоимость часа и итоговую стоимость. "Этап 3. Проверка расчетов" и пример "итоговая сумма не совпадает с суммой отдельных позиций" считаются уже по этим полям.
# Ожидание: часы и ставка пустые, стоимость меньше 100 миллионов, фраза "всего к оплате" не помечена итогом файла, хотя бы одна реальная стоимость остается.
@pytest.mark.skipif(not FINANCE_PDF.exists(), reason="Финансовый PDF договора 1 не лежит в input/")
def test_contract1_finance_pdf_does_not_invent_hours_or_huge_totals():
    package: Package = {
        "package_id": "dogovor-1",
        "documents": [{
            "document_id": "Финансовый-отчет_CRM-за-ноябрь",
            "role": "expense",
            "path": str(FINANCE_PDF),
            "pages": [{"page": 1, "text": ""}],
        }],
    }
    items = extract(package)
    assert any(item["cost"] is not None and abs(item["cost"]) < 100_000_000 for item in items)
    for item in items:
        assert item["labor_hours"] is None
        assert item["hourly_rate"] is None
        if item["cost"] is not None:
            assert abs(item["cost"]) < 100_000_000
        if item["is_total"]:
            assert "всего к оплате" not in item["quote"].lower()