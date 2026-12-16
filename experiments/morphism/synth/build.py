"""Сборка комплекта из согласованной основы и нескольких мутаций.

Манифест записывает посаженные значения. Текст операторам не подсказывает ключ.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta

from experiments.morphism.textutil import MONTH_NAME, mkey

NAMES = (
    "План рассылки",
    "Карта связей",
    "Сопровождение сервиса",
    "Аренда площади",
    "Регистрация участника",
    "Анализ продуктов",
    "Техническая поддержка",
    "Макет стенда",
)

PREP = {
    1: "январе", 2: "феврале", 3: "марте", 4: "апреле", 5: "мае", 6: "июне",
    7: "июле", 8: "августе", 9: "сентябре", 10: "октябре", 11: "ноябре", 12: "декабре",
}

MUTATIONS = {
    1: [],
    2: ["bad_total"],
    3: ["phrase_month", "invoice_month", "act_period"],
    4: ["qty"],
    5: ["bad_page"],
    6: ["bad_docno"],
    7: ["bad_amount"],
    8: ["bad_invoice_sum"],
    9: ["wrong_cite"],
    10: ["deadline"],
    11: ["bad_percent"],
    12: ["bad_clock"],
    13: ["missing_title"],
    14: ["missing_heading"],
    15: ["upd_collapse"],
    16: ["bad_rate"],
    17: ["missing_photo"],
    18: ["early_photo"],
    19: ["bad_printed"],
    20: ["timesheet_month", "payment_month"],
    21: ["bad_sheet", "cert_date", "cert_app"],
    22: ["qty", "bad_amount", "bad_clock"],
    23: ["act_collapse", "price_mismatch"],
    24: [],
    25: [],
    26: ["bad_total", "bad_printed"],
    27: ["phrase_month", "timesheet_month"],
    28: ["qty", "bad_page"],
    29: ["bad_amount", "bad_invoice_sum"],
    30: ["wrong_cite", "deadline"],
    31: ["bad_percent", "bad_clock"],
    32: ["missing_title", "missing_heading"],
    33: ["upd_collapse", "bad_rate"],
    34: ["missing_photo", "payment_month"],
    35: ["early_photo", "cert_date", "cert_app"],
    36: ["act_collapse", "bad_sheet", "invoice_month"],
}


def _iso(day: date) -> str:
    return f"{day.day:02d}.{day.month:02d}.{day.year}"


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    month += delta
    while month < 1:
        month += 12
        year -= 1
    while month > 12:
        month -= 12
        year += 1
    return year, month


def _join(fields: list[str], style: int) -> str:
    if style == 2:
        return " | ".join(fields)
    if style == 1:
        return ". ".join(fields) + "."
    return " ".join(fields)


def build(index: int) -> dict:
    mutations = set(MUTATIONS[index])
    style = index % 3
    month = ((index * 3) % 12) + 1
    year = 2024 + (index % 3)
    start = date(year, month, 1)
    end = date(year, month, monthrange(year, month)[1] if month != 2 else 28)
    if month == 2:
        end = date(year, 2, 28)
    prev_year, prev_month = _shift_month(year, month, -1)
    next_year, next_month = _shift_month(year, month, 1)
    count = 3 + (index % 3)
    items = []
    for number in range(count):
        price = float(1000 * ((index + number) % 7 + 1))
        qty = 2 + (number % 3)
        items.append({
            "id": f"{number + 1}.1",
            "name": NAMES[number % len(NAMES)],
            "qty": qty,
            "price": price,
            "amount": round(price * qty, 2),
        })
    has_act = "act_collapse" in mutations or index % 5 != 0
    has_addendum = "price_mismatch" in mutations or index % 4 == 0
    currency = "bad_rate" in mutations or index % 7 == 0
    contract_price = float(400000 + index * 1000)
    addendum_price = contract_price + 25000 if has_addendum else None
    effective = addendum_price if addendum_price is not None else contract_price
    stated_price = contract_price if "price_mismatch" in mutations else effective
    opened = start - timedelta(days=40 if "deadline" in mutations or index == 24 else 5)
    payable = round(sum(item["amount"] for item in items), 2)
    invoice_total = payable + (90 if "bad_invoice_sum" in mutations else 0)
    percent = 4 + (index % 5)
    base = float(20000 + index * 10)
    expected_percent = round(base * percent / 100, 2)
    stated_percent = expected_percent - (15 if "bad_percent" in mutations else 0)
    app_header = str(10 + index)
    app_body = str(30 + index) if "cert_app" in mutations else app_header
    cert_cited = _iso(date(year, month, 3))
    cert_found = _iso(date(next_year, next_month, 3)) if "cert_date" in mutations else cert_cited
    sheet_parts = [float(800 + index), float(450 + index)]
    sheet_sum = round(sum(sheet_parts), 2)
    sheet_total = sheet_sum + (500 if "bad_sheet" in mutations else 0)
    row_sum = payable
    later = end + timedelta(days=40)
    currency_code = "CNY" if index % 2 == 0 else "USD"
    invoice_date = date(year, month, 16)
    rate_date = date(next_year, next_month, 2) if "bad_rate" in mutations else invoice_date
    pay_date = date(next_year, next_month, 2)

    def work_fields(item: dict, *, qty: int | None = None, amount: float | None = None, fact: str | None = None, printed: str | None = None, page: int | None = None, doc_no: str | None = None, doc_date: str | None = None, cert: str | None = None) -> str:
        fields = [
            f"пункт {item['id']}",
            item["name"],
            "услуга",
            f"количество {qty if qty is not None else item['qty']}",
            f"цена {item['price']:.2f}",
            f"сумма {(amount if amount is not None else item['amount']):.2f}",
        ]
        if fact is not None:
            fields.append(f"факт {fact}")
        if printed is not None:
            fields.append(f"номер {printed}")
        if page is not None:
            fields.append(f"стр. {page}")
        if doc_no and doc_date:
            fields.append(f"№ {doc_no} от {doc_date}")
        if cert:
            fields.append(f"справка от {cert}")
        words = _join(fields, style).split(" ")
        lines: list[str] = []
        current = ""
        for word in words:
            if current and len(current) + 1 + len(word) > 70:
                lines.append(current)
                current = word
            else:
                current = f"{current} {word}".strip()
        if current:
            lines.append(current)
        lines.append("")
        return lines

    expect: list[dict] = []

    def add(rule: str, key: dict) -> None:
        expect.append({"id": f"s{index:02d}-{len(expect) + 1}", "rule": rule, "key": {k: str(v) for k, v in key.items()}})

    # Страницы финансового отчета собираются после того, как известны номера страниц.
    primary_pages: list[list[str]] = []
    located: list[dict] = []
    for number, item in enumerate(items):
        doc_no = f"SF-{index}-{number}"
        doc_date = _iso(date(year, month, 10 + number))
        is_currency = currency and number == len(items) - 1
        amount = item["amount"]
        page = [
            f"Счет-фактура № {doc_no} от {_iso(pay_date if is_currency else date(year, month, 10 + number))}",
            f"Сумма {amount:.2f}",
            "Часы 349",
            f"Без налога {round(amount * 5 / 6, 2):.2f}",
            f"Налог {round(amount / 6, 2):.2f}",
            f"С налогом {amount:.2f}",
        ]
        if is_currency:
            page.append(f"Валюта: {currency_code}")
            page.append(f"Дата счета: {_iso(invoice_date)}")
            page.append(f"Курс Банка России на {_iso(rate_date)}")
        if number == 0:
            page.append("Часы и оплата рядом, это не одна сумма")
        primary_pages.append(page)
        located.append({"item": number, "doc_no": doc_no, "doc_date": doc_date, "start": 0, "cont": None})

    # Таблица занимает страницу 1, затем первичка. Первая имеет страницу продолжения.
    cursor = 2
    for number, loc in enumerate(located):
        loc["start"] = cursor
        cursor += 1
        if number == 0:
            loc["cont"] = cursor
            cursor += 1

    finance_rows = []
    rendered_amounts: list[float] = []
    target = 1 if len(items) > 1 else 0
    for number, item in enumerate(items):
        loc = located[number]
        qty = item["qty"] + (3 if "qty" in mutations and number == target else 0)
        amount = item["amount"] + (80 if "bad_amount" in mutations and number == target else 0)
        printed = item["id"]
        if "bad_printed" in mutations and number == target:
            printed = str(number + 1)
        cited_page = loc["cont"] or loc["start"]
        cited_no = loc["doc_no"]
        if "bad_page" in mutations and number == target:
            cited_page = located[0]["start"]
        if "bad_docno" in mutations and number == target:
            cited_no = located[0]["doc_no"]
            cited_page = loc["start"]
        cert = cert_cited if number == target else None
        rendered_amounts.append(amount)
        finance_rows.extend(work_fields(
            item, qty=qty, amount=amount, printed=printed, page=cited_page,
            doc_no=cited_no, doc_date=loc["doc_date"], cert=cert,
        ))
        if ("bad_page" in mutations or "bad_docno" in mutations) and number == target:
            host_page = cited_page
            host = next(item_loc for item_loc in located if item_loc["start"] == host_page or item_loc["cont"] == host_page)
            found_no = host["doc_no"]
            add("R10", {
                "kind": "requisites",
                "work": item["id"],
                "cited_page": str(cited_page),
                "found_page": str(located[number]["start"] if cited_no == loc["doc_no"] else located[0]["start"]),
                "cited_no": cited_no,
                "found_no": found_no,
            })
        if "qty" in mutations and number == target and has_act and "act_collapse" not in mutations:
            add("R9", {"work": item["id"], "act_qty": str(item["qty"]), "finance_qty": str(qty)})
        if "bad_amount" in mutations and number == target:
            add("R11", {"work": item["id"], "row": mkey(amount), "primary": mkey(item["amount"])})
        if printed != item["id"]:
            add("R24", {"printed": printed, "calc": item["id"]})

    rendered_sum = round(sum(rendered_amounts), 2)
    stated_total = rendered_sum + (1000 + index if "bad_total" in mutations else 0)
    if "bad_total" in mutations:
        add("R5", {"table": "actual", "rows": mkey(rendered_sum), "total": mkey(stated_total)})
    if "bad_sheet" in mutations:
        add("R5", {"table": "sheet", "rows": mkey(sheet_sum), "total": mkey(sheet_total)})
    if "bad_percent" in mutations:
        add("R15", {"stated": mkey(stated_percent), "expected": mkey(expected_percent)})
    if currency and rate_date != invoice_date:
        add("R22", {"invoice_date": _iso(invoice_date)})
    if "cert_date" in mutations:
        add("R10", {"kind": "certificate", "work": items[target]["id"], "cited": cert_cited, "found": cert_found})
    if "cert_app" in mutations:
        add("R10", {"kind": "application", "header": app_header, "body": app_body})
    if "deadline" in mutations:
        add("R14", {"work": items[0]["id"]})
    if "wrong_cite" in mutations and has_act:
        other = items[0] if target != 0 else items[1]
        add("R13", {"cited": items[target]["id"], "amount": mkey(other["price"]), "price": mkey(items[target]["price"])})
    if "price_mismatch" in mutations:
        add("R21", {"stated": mkey(stated_price), "effective": mkey(effective)})
    if "bad_invoice_sum" in mutations and has_act and "act_collapse" not in mutations:
        add("R12", {"invoice": mkey(invoice_total), "payable": mkey(payable)})
    if "phrase_month" in mutations:
        add("R8", {"kind": "phrase", "stated": MONTH_NAME[prev_month], "package": MONTH_NAME[month]})
    if "invoice_month" in mutations:
        add("R8", {"kind": "invoice-month", "stated": MONTH_NAME[prev_month], "package": MONTH_NAME[month]})
    if "act_period" in mutations and has_act:
        actual_start = date(next_year, next_month, 1)
        actual_end = date(next_year, next_month, 28)
        add("R8", {
            "kind": "act-period",
            "stated": f"{_iso(actual_start)}-{_iso(actual_end)}",
            "package": f"{_iso(start)}-{_iso(end)}",
        })
    if "timesheet_month" in mutations:
        sheet_start = date(prev_year, prev_month, 1)
        sheet_end = date(prev_year, prev_month, 28)
        add("R8", {
            "kind": "timesheet",
            "stated": f"{_iso(sheet_start)}-{_iso(sheet_end)}",
            "package": f"{_iso(start)}-{_iso(end)}",
        })
    if "payment_month" in mutations:
        add("R8", {"kind": "payment", "stated": MONTH_NAME[prev_month], "package": MONTH_NAME[month]})
    if "bad_clock" in mutations:
        add("R16", {"time": "12:200"})
    if "missing_title" in mutations:
        add("R18", {"kind": "title", "document": "substantive"})
    if "missing_heading" in mutations:
        add("R18", {"kind": "numbering", "point": items[-1]["id"]})
    if "upd_collapse" in mutations:
        add("R19", {"kind": "upd", "lines": "1", "calc_lines": str(len(items))})
    if "act_collapse" in mutations:
        add("R19", {"kind": "act", "lines": "1", "calc_lines": str(len(items))})
    if "missing_photo" in mutations:
        add("R23", {"point": items[0]["id"]})
    if "early_photo" in mutations:
        add("R23", {"point": items[0]["id"], "date": _iso(date(year, month, 2))})

    table = [
        "ФИНАНСОВЫЙ ОТЧЕТ",
        "УТВЕРЖДАЮ",
        f"за период с {_iso(start)} по {_iso(end)}",
        "Диадок",
        "Диадок",
        "Фактические затраты",
        "",
        *finance_rows,
        f"Итого {stated_total:.2f}",
        "",
        "Расчет штатных затрат",
        "",
        f"Оплата труда {sheet_parts[0]:.2f}",
        "",
        f"Взносы {sheet_parts[1]:.2f}",
        "",
        f"Итого стоимость (с НДС) {sheet_total:.2f}",
        "",
        f"ФОТ сотрудников {base:.2f}",
        "",
        f"Надбавка ({percent}%) {stated_percent:.2f}",
    ]
    finance_pages = [table]
    for number, page in enumerate(primary_pages):
        finance_pages.append(page)
        if number == 0:
            finance_pages.append([f"Продолжение № {located[0]['doc_no']}"])
    sheet_start = date(prev_year, prev_month, 1) if "timesheet_month" in mutations else start
    sheet_end = date(prev_year, prev_month, 28) if "timesheet_month" in mutations else end
    finance_pages.append([
        f"ТАБЕЛЬ № TB-{index}",
        f"{_iso(sheet_start)} {_iso(sheet_start)} {_iso(sheet_end)}",
    ])
    finance_pages.append([
        f"Бухгалтерская справка № СП-{index}",
        f"Дата: {cert_found}",
        f"Заявка № {app_header}",
        f"Заявка № {app_body}",
    ])
    finance_pages.append([
        f"Платежное поручение № ZP-{index}",
        f"Назначение платежа: заработная плата за {MONTH_NAME[next_month]}.",
    ])
    finance_pages.append([
        f"Платежное поручение № NP-{index}",
        "Назначение платежа: оплата услуг без указания месяца.",
    ])
    if "payment_month" in mutations:
        finance_pages.append([
            f"Платежное поручение № MP-{index}",
            f"Назначение платежа: услуги за {MONTH_NAME[prev_month]}.",
        ])

    calc_no = (1, 2, 4)[index % 3]
    contract = [
        f"Договор № K-{index}",
        f"Дата договора: {_iso(opened)}",
        f"Цена договора составляет {contract_price:.2f}",
        f"Предмет договора: Сопровождение проекта {index}",
        f"Приложение № {calc_no}",
        "Калькуляция",
        "",
    ]
    for item in items:
        contract.extend(work_fields(item))
    contract.append(f"Итого {row_sum:.2f}")
    contract += [
        f"Приложение № {calc_no + 1}",
        "Техническое задание",
        "",
    ]
    for number, item in enumerate(items):
        extra = ""
        if number == 0 and ("deadline" in mutations or index == 24):
            extra = " Срок: в течение 10 дней с даты договора."
        contract.append(f"Пункт {item['id']} {item['name']}.{extra}")
        contract.append("")
    if "early_photo" in mutations:
        contract.append(f"Монтажные работы пункта {items[0]['id']}: {_iso(date(year, month, 15))}")
        contract.append("")
    contract += [
        "Приложение № 9",
        "Регламент",
        "",
        "Титульный лист содержит блок УТВЕРЖДАЮ.",
        "",
        "Нумерация отчета повторяет пункты технического задания.",
        "",
        f"Пункт {items[0]['id']}: фотоматериалы подтверждают услугу.",
        "",
    ]

    report = ["СОДЕРЖАТЕЛЬНЫЙ ОТЧЕТ"]
    if "missing_title" not in mutations:
        report.append("УТВЕРЖДАЮ")
    report.append(f"Период оказания услуг с {_iso(start)} по {_iso(end)}")
    report.append("Подписано в ЭДО")
    for number, item in enumerate(items):
        if "missing_heading" in mutations and number == len(items) - 1:
            continue
        report.append(f"Пункт {item['id']} {item['name']}")
    if "missing_photo" not in mutations:
        if "early_photo" in mutations:
            report.append(f"Фото пункта {items[0]['id']} {_iso(date(year, month, 2))}")
        else:
            report.append(f"Фото пункта {items[0]['id']}")
    report.append("Снимок экрана без даты")
    report.append("11:00")
    if "bad_clock" in mutations:
        report.append("12:200")
    if "phrase_month" in mutations:
        report.append(f"В {PREP[prev_month]} осуществлено 4 рассылки")
    report_pages = [report, []]

    documents = {
        "Договор.pdf": [contract],
        "Финансовый отчет.pdf": finance_pages,
        "Содержательный отчет.pdf": report_pages,
        "Счет.pdf": [[
            f"Счет на оплату от {_iso(later)}",
            f"(за {MONTH_NAME[prev_month if 'invoice_month' in mutations else month]})",
            f"Месяц услуг: {MONTH_NAME[prev_month if 'invoice_month' in mutations else month]}",
            f"Всего к оплате: {invoice_total:.2f}",
            f"Наименование: Сопровождение проекта {index}",
        ]],
        "УПД.pdf": [[
            "Комплекс услуг по договору" if "upd_collapse" in mutations
            else line
            for item in items
            for line in (["Комплекс услуг по договору"] if "upd_collapse" in mutations else work_fields(item))
        ][:1 if "upd_collapse" in mutations else None]],
    }
    if has_act:
        act = [
            f"за период с {_iso(start)} по {_iso(end)}",
            "Позиции акта",
            "",
        ]
        if "act_period" in mutations:
            act.insert(1, f"Фактический срок оказания услуг с {_iso(date(next_year, next_month, 1))} по {_iso(date(next_year, next_month, 28))}")
        if "act_collapse" in mutations:
            act.append("Комплекс услуг по договору")
        else:
            for number, item in enumerate(items):
                fact = f"{item['amount'] + 500:.2f}" if number == 0 else f"{item['amount']:.2f}"
                act.extend(work_fields(item, fact=fact))
        act.append(f"Итого {payable:.2f}")
        if "wrong_cite" in mutations:
            other = items[0] if target != 0 else items[1]
            act.append(
                f"не подтверждены расходы на сумму {other['price']:.2f} по пункту {items[target]['id']}"
            )
        elif index in (1, 24):
            act.append(
                f"не подтверждены расходы на сумму {items[0]['price']:.2f} по пункту {items[0]['id']}"
            )
        act.append(f"к уплате Исполнителю: {payable:.2f}")
        act.append(f"Предусмотрено договором: {stated_price:.2f}")
        documents["Акт.pdf"] = [act]
    if has_addendum:
        addendum = [
            "Дополнительное соглашение",
            f"Цена договора составляет {addendum_price:.2f}",
        ]
        if index == 24:
            addendum.append(f"Пункт {items[0]['id']}: срок перенесен, работа допускается в периоде комплекта")
        documents["Дополнительное соглашение.pdf"] = [addendum]

    return {
        "id": f"s{index:02d}",
        "split": "train" if index <= 24 else "holdout",
        "expect": expect,
        "documents": documents,
        "addendum": has_addendum,
    }
