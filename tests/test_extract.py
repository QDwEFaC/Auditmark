"""Извлечение читает текст страниц и возвращает работы со цитатой из этого текста.

Механизм подготовки входа. Ниже фрагменты из примеров заказчика, они передаются
в extract как текст страницы Package. Путь файла текстовый, поэтому ветка PDF не
участвует. Содержательный отчет по CRM-маркетингу за ноябрь 2025 года дает
заголовки услуг и фразы о выполненной работе. Отчет по личному кабинету за март
2025 года дает нумерованный аудит и строку «Вывод» без номера. Финансовый отчет
за ноябрь 2025 года дает строку услуги с двумя суммами и строку итога. Поля,
которых в этих фрагментах нет, добавлены синтетическими строками
того же предмета: цифра в названии, пробел в сумме, категория, срок, требование,
часы в отчете и строка заявки.

Проверки. У каждой записи полный набор ключей WorkItem. Цитата входит в текст
своей страницы. Неизвестное значение равно None. Уверенность правила равна 0.95.
Стоимость из текста не заменяется произведением часов на ставку.

Алгоритм принятия решения. Читаются роли application, calculation, specification,
report и expense. Роли evidence и other пропускаются. Номер задачи — это
начальный номер вида 3.2 или 3.2.1, в том числе после слова «Задача». Номер
заявки или договора рядом с номером задачи в task_number не записывается.
Название — это имя работы. Подписи «Трудоемкость», «Ставка», «Стоимость»,
«Категория», «Срок», «Требование» и их значения в название не входят. Цифра
внутри названия остается в названии. Часы берутся после «Трудоемкость» или
«Часы», ставка после «Ставка», стоимость после «Стоимость». В строке расхода без
этих подписей последнее денежное число — фактическая стоимость, а количество и
плановая сумма не становятся часами и ставкой. «Итого» и «Всего» дают одну
запись с is_total и стоимостью, равной последнему числу строки. В отчете фраза
после номера о том, что сделано, записывается в completed_work. Если у этой
фразы нет отдельного заголовка, title совпадает с completed_work. Если имя уже
стоит отдельной нумерованной строкой, у повествовательной строки - title пустой.
Строка «Вывод»
без номера дописывается в completed_work предыдущей работы и новой записи не
создает. Срок из оборота «в течение 10 дней» записывается в deadline. Оборот
«должна содержать» записывается в result_requirements.
"""

from contracts import Package, WorkItem
from extract import extract

from helpers import CALC_TEXT, SPEC_TEXT, validate


def package_with(*documents: tuple[str, str, str]) -> dict:
    return {
        "package_id": "extract-case",
        "documents": [
            {
                "document_id": document_id,
                "role": role,
                "path": f"{document_id}.txt",
                "pages": [{"page": 1, "text": text}],
            }
            for document_id, role, text in documents
        ],
    }


def by_task(items: list[dict], number: str) -> dict:
    found = [item for item in items if item.get("task_number") == number]
    assert len(found) == 1
    return found[0]


def test_extract_reads_hours_rate_cost_and_total():
    package = package_with(("calculation", "calculation", CALC_TEXT))
    validate(package, Package)

    items = extract(package)

    assert items
    for item in items:
        validate(item, WorkItem)
        assert item["document_id"] == "calculation"
        assert item["page"] == 1
        assert item["quote"] in CALC_TEXT

    twelve = by_task(items, "1")
    assert twelve["labor_hours"] == 12
    assert twelve["hourly_rate"] == 2000
    assert twelve["cost"] == 30000
    assert twelve["is_total"] is False

    five = by_task(items, "2")
    assert five["labor_hours"] == 5
    assert five["hourly_rate"] == 2000
    assert five["cost"] == 15000

    totals = [item for item in items if item.get("is_total")]
    assert len(totals) == 1
    assert totals[0]["cost"] == 240000


def test_extract_reads_task_number_and_title_from_specification():
    package = package_with(("specification", "specification", SPEC_TEXT))

    items = extract(package)

    maps = by_task(items, "3.2")
    assert "карт" in maps["title"].lower()
    assert maps["quote"] in SPEC_TEXT

    missing = by_task(items, "5.4")
    assert "макет" in missing["quote"].lower()


# Фрагменты примеров заказчика. Каждая строка — одна логическая строка страницы.
REPORT_CRM = "\n".join(
    [
        "3.2.Разработка карт коммуникаций",
        (
            "3.2.1.Исполнитель в течение в течение 10 дней с даты окончания оказания услуг "
            "по п 3.1. Технического задания разработал первичную карту коммуникаций, "
            "а именно визуализированный план, включающий все форматы, каналы, цепочки "
            "коммуникаций с аудиторией Заказчика."
        ),
        "3.3.Разработка планов рассылок",
        (
            "3.3.2.План рассылки представляет собой Excel-таблицу со следующими полями: "
            "тип рассылки, дата отправки, сегмент получателей, название рассылки, общее "
            "описание содержания рассылки. Таблица должна содержать детализацию не менее "
            "12 Email-рассылок в месяц."
        ),
    ]
)
REPORT_CABINET = "\n".join(
    [
        "1. Аудит контура lkmec-db01p",
        (
            "Вывод: в ходе аудита были выявлены ошибки в репликации базе данных MongoDB, "
            "не влияющих на работоспособность и поддержку Личного кабинета lk.moscow-export.ru"
        ),
        "2. Аудит контура lkmec-db02p",
        "Вывод: критичных сбоев не обнаружено",
    ]
)
EXPENSE_NOVEMBER = "\n".join(
    [
        "1. Ежемесячная оплата сервиса рассылок месяц 1 250000,00 175000,00",
        "4. Разработка карт коммуникаций услуга 1 70000,00 70000,00",
        "Итого с НДС: 847000,00 772000,00",
    ]
)

# Синтетика закрывает поля ТЗ, которых нет отдельной подписью в фрагментах выше.
CALC_SPACED = (
    "Задача 4. Форма 4 для подписчиков. "
    "Трудоемкость: 3 часа. Ставка: 2 000 руб. Стоимость: 6 000 руб."
)
SPEC_FIELDS = (
    "Задача 3.2. Разработать карту коммуникаций с подписчиком. "
    "Категория: Рассылки. Срок: 30.11.2025. Требование: передать схему."
)
REPORT_HOURS = (
    "Задача 3.2. Подготовлена схема общения с подписной базой. Трудоемкость: 8 часов."
)
APPLICATION_LINE = (
    "Заявка К25-174. Задача 3.2. Разработка карт коммуникаций. "
    "Категория: CRM. Срок: 30.12.2026."
)
CALC_PRODUCT = "\n".join(
    [
        "Задача 9. Подготовка материалов. Трудоемкость: 12 часов. Ставка: 2 000 руб. Стоимость: 30 000 руб.",
        "Итого: 240000 руб.",
    ]
)


def _ready(items: list[dict], page_text: str) -> None:
    assert items
    for item in items:
        validate(item, WorkItem)
        assert item["quote"] in page_text
        assert item["confidence"] == 0.95


def test_customer_report_reads_service_name_and_completed_work():
    items = extract(package_with(("report", "report", REPORT_CRM)))
    _ready(items, REPORT_CRM)
    assert len(items) == 4

    maps = by_task(items, "3.2")
    assert maps["title"] == "Разработка карт коммуникаций"
    assert maps["completed_work"] is None
    assert maps["labor_hours"] is None

    done = by_task(items, "3.2.1")
    assert done["title"] is None
    assert "разработал первичную карту коммуникаций" in done["completed_work"]
    assert "10 дней" in done["deadline"]
    assert done["quote"].startswith("3.2.1.")

    plans = by_task(items, "3.3")
    assert plans["title"] == "Разработка планов рассылок"

    table = by_task(items, "3.3.2")
    assert table["title"] is None
    assert "не менее 12 Email-рассылок" in table["result_requirements"]
    assert "План рассылки представляет собой Excel-таблицу" in table["completed_work"]


def test_customer_report_attaches_conclusion_to_previous_task():
    items = extract(package_with(("report", "report", REPORT_CABINET)))
    _ready(items, REPORT_CABINET)
    assert len(items) == 2

    first = by_task(items, "1")
    assert first["title"] == "Аудит контура lkmec-db01p"
    assert "ошибки в репликации" in first["completed_work"]

    second = by_task(items, "2")
    assert second["title"] == "Аудит контура lkmec-db02p"
    assert "критичных сбоев не обнаружено" in second["completed_work"]


def test_customer_expense_keeps_actual_cost_without_inventing_hours():
    items = extract(package_with(("expense", "expense", EXPENSE_NOVEMBER)))
    _ready(items, EXPENSE_NOVEMBER)
    assert len(items) == 3

    mail = by_task(items, "1")
    assert mail["title"] == "Ежемесячная оплата сервиса рассылок"
    assert mail["labor_hours"] is None
    assert mail["hourly_rate"] is None
    assert mail["cost"] == 175000
    assert mail["is_total"] is False

    maps = by_task(items, "4")
    assert maps["title"] == "Разработка карт коммуникаций"
    assert maps["labor_hours"] is None
    assert maps["cost"] == 70000

    totals = [item for item in items if item["is_total"]]
    assert len(totals) == 1
    assert totals[0]["cost"] == 772000
    assert totals[0]["task_number"] is None


def test_synthetic_title_digit_and_spaced_amounts_stay_in_their_fields():
    items = extract(package_with(("calculation", "calculation", CALC_SPACED)))
    _ready(items, CALC_SPACED)
    item = by_task(items, "4")
    assert item["title"] == "Форма 4 для подписчиков"
    assert item["labor_hours"] == 3
    assert item["hourly_rate"] == 2000
    assert item["cost"] == 6000
    assert item["category"] is None
    assert item["deadline"] is None
    assert item["result_requirements"] is None
    assert item["completed_work"] is None


def test_synthetic_specification_splits_category_deadline_and_requirement():
    items = extract(package_with(("specification", "specification", SPEC_FIELDS)))
    _ready(items, SPEC_FIELDS)
    item = by_task(items, "3.2")
    assert item["title"] == "Разработать карту коммуникаций с подписчиком"
    assert item["category"] == "Рассылки"
    assert item["deadline"] == "30.11.2025"
    assert item["result_requirements"] == "передать схему"
    assert item["completed_work"] is None
    assert item["labor_hours"] is None


def test_synthetic_report_hours_do_not_replace_completed_work():
    items = extract(package_with(("report", "report", REPORT_HOURS)))
    _ready(items, REPORT_HOURS)
    item = by_task(items, "3.2")
    assert item["completed_work"] == "Подготовлена схема общения с подписной базой"
    assert item["title"] == item["completed_work"]
    assert item["labor_hours"] == 8
    assert item["hourly_rate"] is None
    assert item["cost"] is None


def test_synthetic_application_keeps_task_number():
    items = extract(package_with(("application", "application", APPLICATION_LINE)))
    _ready(items, APPLICATION_LINE)
    item = by_task(items, "3.2")
    assert item["title"] == "Разработка карт коммуникаций"
    assert item["category"] == "CRM"
    assert item["deadline"] == "30.12.2026"
    assert item["task_number"] == "3.2"


def test_stated_cost_is_not_replaced_by_the_product():
    items = extract(package_with(("calculation", "calculation", CALC_PRODUCT)))
    _ready(items, CALC_PRODUCT)
    item = by_task(items, "9")
    assert item["labor_hours"] == 12
    assert item["hourly_rate"] == 2000
    assert item["cost"] == 30000
    assert item["title"] == "Подготовка материалов"
    totals = [row for row in items if row["is_total"]]
    assert len(totals) == 1
    assert totals[0]["cost"] == 240000


# Правило: пустая страница отчета не заполняется строками другого документа.
# Пункт ТЗ: "Этап 1. Извлечение информации" берет сведения из самого документа. "Этап 2. Сопоставление документов" выявляет задачи, отсутствующие в отчете. Перенос строк калькуляции на пустой отчет скрыл бы такой пропуск.
# Ожидание: строки калькуляции остаются, у работ document_id не равен report.
# R7. Пустая страница отчета не доказывает отсутствие работ.
def test_empty_report_page_does_not_borrow_rows_from_another_document():
    package = package_with(
        ("report", "report", ""),
        ("calculation", "calculation", CALC_TEXT),
    )
    items = extract(package)
    assert items
    assert all(item["document_id"] != "report" for item in items)


# R3. Цена без налога, налог и сумма с налогом не становятся часами и ставкой.
def test_tax_breakdown_does_not_become_hours_and_rate():
    text = "150 000 без НДС, НДС 30 000, всего 180 000"
    items = extract(package_with(("expense", "expense", text)))
    assert items
    for item in items:
        assert item["labor_hours"] is None
        assert item["hourly_rate"] is None
    assert any(item["cost"] == 180000 for item in items)


# R4. Склеенные часы и сумма не являются одной итоговой стоимостью.
def test_glued_hours_and_payroll_are_not_one_total():
    items = extract(package_with(("calculation", "calculation", "Итого 349 346 259,91")))
    assert items
    assert all(item["cost"] != 349346259.91 for item in items)


# R14. Срок "в течение 10 дней" извлекается из постановки.
def test_analysis_deadline_is_ten_days_from_the_contract():
    text = "3.1.1. Анализ проводится в течение 10 дней с даты договора."
    items = extract(package_with(("specification", "specification", text)))
    assert len(items) == 1
    assert items[0]["task_number"] == "3.1.1"
    assert "10 дней" in (items[0]["deadline"] or "")


# R21. Калькуляция из дополнительного соглашения сохраняет строку услуги и новый итог.
def test_addendum_calculation_keeps_the_service_row_and_the_new_total():
    text = "\n".join([
        "Задача 1. Анализ продуктов заказчика. Стоимость: 210000 руб.",
        "Итого: 8076500 руб.",
    ])
    items = extract(package_with(("calculation", "calculation", text)))
    rows = [item for item in items if not item["is_total"]]
    totals = [item for item in items if item["is_total"]]
    assert len(rows) == 1
    assert rows[0]["labor_hours"] is None
    assert rows[0]["hourly_rate"] is None
    assert rows[0]["cost"] == 210000
    assert len(totals) == 1
    assert totals[0]["cost"] == 8076500


def test_evidence_and_other_customer_text_yield_no_work_items():
    package = package_with(
        ("act", "evidence", REPORT_CRM),
        ("dogovor", "other", EXPENSE_NOVEMBER),
    )
    assert extract(package) == []
 
# R1. Цитата строки равна тексту этой строки.   
def test_quote_is_exact_line_not_neighbor():
    text = "Задача 1. Подготовка. Трудоемкость: 5. Ставка: 1000. Стоимость: 5000."
    items = extract(package_with(("calculation", "calculation", text)))
    assert items
    assert items[0]["quote"] == text
  
# R2. Номер колонки и шапка бланка не являются работой.  
def test_column_numbers_do_not_become_work_item():
    text = "1 | 1а | 1б | 2 | 2а | 3 | 4 | 5 | 6"
    items = extract(package_with(("calculation", "calculation", text)))
    assert items == []
 
# R4. Склеенные соседние колонки не являются одной суммой.   
def test_glued_hours_and_money_are_not_one_total():
    text = "349 346 259,91"
    items = extract(package_with(("calculation", "calculation", text)))
    # Если строка не является итогом и не содержит явных полей, WorkItem не создается
    assert all(item["cost"] != 349346259.91 for item in items)
