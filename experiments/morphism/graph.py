"""Узлы комплекта: строки, итоги, ссылки, сроки. Кограница считается отдельно."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from experiments.morphism.plane import cost_table, invoice_total, money_near, read_plane, service_month, spoken_period
from experiments.morphism.read import Bundle, Doc
from experiments.morphism.textutil import money, month_of

UNITS = r"шт|услуга|месяц|кв\.м\."
MONEY = r"\d{1,3}(?: \d{3})*\.\d{2}|\d+\.\d{2}"
ITEM_ID = r"\d+(?:\.\d+)*"


@dataclass
class Work:
    id: str
    name: str
    qty: int | None
    price: float | None
    amount: float | None
    fact: float | None
    printed: str | None
    cited_page: int | None
    doc_no: str | None
    doc_date: str | None
    cert_date: str | None
    quote: str
    document: str
    page: int


@dataclass
class Table:
    name: str
    rows: list[Work] = field(default_factory=list)
    amounts: list[float] = field(default_factory=list)
    total: float | None = None
    totals: int = 0
    quote: str = ""
    document: str = ""


@dataclass
class Primary:
    kind: str
    number: str
    date: str | None
    amount: float | None
    page: int
    end_page: int
    currency: str | None
    invoice_date: str | None
    rate_date: str | None
    purpose: str
    cert_date: str | None
    applications: list[str]
    timesheet: tuple[str, str] | None
    quote: str
    document: str


@dataclass
class Graph:
    period: tuple[str, str] | None = None
    act_actual: tuple[str, str] | None = None
    calc: list[Work] = field(default_factory=list)
    tables: list[Table] = field(default_factory=list)
    primaries: list[Primary] = field(default_factory=list)
    invoice_total: float | None = None
    invoice_month: int | None = None
    payable: float | None = None
    stated_price: float | None = None
    effective_price: float | None = None
    contract_date: str | None = None
    deadlines: dict[str, int] = field(default_factory=dict)
    moved: set[str] = field(default_factory=set)
    unconfirmed: tuple[float, str] | None = None
    report_name: str = ""
    report_points: set[str] = field(default_factory=set)
    photos: set[str] = field(default_factory=set)
    photo_dates: dict[str, str] = field(default_factory=dict)
    photo_required: set[str] = field(default_factory=set)
    mount_dates: dict[str, str] = field(default_factory=dict)
    title_required: bool = False
    numbering_required: bool = False
    title_report: bool = False
    title_finance: bool = False
    phrases: list[tuple[int, str]] = field(default_factory=list)
    act_actual_quote: str = ""
    title_clause: str = ""
    invoice_quote: str = ""
    photo_clause: dict[str, str] = field(default_factory=dict)
    tz_quote: dict[str, str] = field(default_factory=dict)
    clocks: list[tuple[str, str, int]] = field(default_factory=list)
    upd_lines: int = 0
    act_lines: int = 0
    tz_ids: set[str] = field(default_factory=set)
    finance_name: str = ""
    finance_text: str = ""
    points: list = field(default_factory=list)


def _continues(line: str) -> bool:
    """Перенос строки, а не новая запись. "пункт" начинает строку работы."""
    text = line.strip()
    if re.match(rf"^(?:пункт|п\.)\s*{ITEM_ID}", text, re.I):
        return False
    if re.match(r"^[a-zа-яё]", text):
        return True
    if re.match(r"^[\d|]", text) and not re.match(r"^\d{1,2}:\d{2,3}$", text):
        return True
    return False


def _paragraphs(doc: Doc) -> list[tuple[int, str]]:
    found = []
    for page in doc.pages:
        buf = ""

        def flush() -> None:
            nonlocal buf
            if buf.strip():
                found.append((page.number, buf.strip()))
            buf = ""

        for raw in page.text.splitlines():
            line = raw.strip()
            if not line:
                flush()
                continue
            if buf and _continues(line):
                buf = f"{buf} {line}"
                continue
            flush()
            buf = line
        flush()
    return found


def _lines(doc: Doc | None) -> list[tuple[int, str]]:
    if doc is None:
        return []
    out = []
    for page in doc.pages:
        for line in page.text.splitlines():
            out.append((page.number, line.strip()))
    return out


def _norm(line: str) -> str:
    text = re.sub(r"\s+", " ", line.replace("|", " ")).strip()
    return text.strip(".")


def _moneys(text: str) -> list[float]:
    found = []
    for raw in re.findall(MONEY, text):
        value = money(raw)
        if value is not None:
            found.append(value)
    return found


def _work(line: str, document: str, page: int) -> Work | None:
    raw = line.strip()
    text = _norm(raw)
    ident = re.search(rf"(?:пункт(?:\s+калькуляции)?|п\.)\s*({ITEM_ID})", text, re.I)
    if not ident:
        return None
    unit = re.search(rf"\b({UNITS})\b", text, re.I)
    qty_match = re.search(r"(?:количество|кол-во)\s+(\d+)", text, re.I)
    qty = int(qty_match.group(1)) if qty_match else None
    name = ""
    if unit:
        name = text[ident.end() : unit.start()].strip(" .")
    printed = re.search(rf"номер(?:\s+строки)?\s+({ITEM_ID})", text, re.I)
    cited = re.search(r"стр(?:аница|\.)\s*(\d+)", text, re.I)
    doc = re.search(rf"№\s*([A-Za-zА-Яа-я0-9-]+)\s+от\s+(\d{{2}}\.\d{{2}}\.\d{{4}})", text)
    fact = re.search(rf"факт\s+({MONEY}|-)", text, re.I)
    cert = re.search(r"справка от\s+(\d{2}\.\d{2}\.\d{4})", text, re.I)
    values = _moneys(text)
    price = values[0] if values else None
    amount = values[1] if len(values) > 1 else (values[0] if values else None)
    fact_value = None
    if fact and fact.group(1) != "-":
        fact_value = money(fact.group(1))
    return Work(
        ident.group(1), name, qty, price, amount, fact_value,
        printed.group(1) if printed else None,
        int(cited.group(1)) if cited else None,
        doc.group(1) if doc else None,
        doc.group(2) if doc else None,
        cert.group(1) if cert else None,
        raw, document, page,
    )


def _period_pair(text: str) -> tuple[str, str] | None:
    match = re.search(
        r"(?:за период|период оказания услуг|фактический срок оказания услуг)\s+с\s+(\d{2}\.\d{2}\.\d{4})\s+по\s+(\d{2}\.\d{2}\.\d{4})",
        text,
        re.I,
    )
    if not match:
        return None
    return match.group(1), match.group(2)


def _primary(page_text: str, page: int, document: str) -> Primary | None:
    text = _norm(page_text)
    title = re.search(
        r"(Счет-фактура|Платежное поручение|Бухгалтерская справка|Письмо|ТАБЕЛЬ)\s*№\s*([A-Za-zА-Яа-я0-9-]+)",
        text,
        re.I,
    )
    if not title and not text.lower().startswith("бухгалтерская справка"):
        cont = re.search(r"Продолжение\s*№\s*([A-Za-zА-Яа-я0-9-]+)", text, re.I)
        if cont:
            return Primary("cont", cont.group(1), None, None, page, page, None, None, None, "", None, [], None, text, document)
        return None
    if title:
        kind = title.group(1).lower()
        number = title.group(2)
    else:
        kind, number = "справка", ""
    dated = re.search(r"от\s+(\d{2}\.\d{2}\.\d{4})", text, re.I)
    labeled = re.search(rf"Сумма\s+({MONEY})", text, re.I)
    amount = money(labeled.group(1)) if labeled else None
    currency = re.search(r"Валюта:\s*([A-Z]{3})", text)
    invoice = re.search(r"Дата счета:\s*(\d{2}\.\d{2}\.\d{4})", text, re.I)
    rate = re.search(r"Курс Банка России на\s+(\d{2}\.\d{2}\.\d{4})", text, re.I)
    purpose = ""
    purpose_match = re.search(r"Назначение платежа:[^.]*", text, re.I)
    if purpose_match:
        purpose = purpose_match.group(0)
    cert_date = re.search(r"Дата:\s*(\d{2}\.\d{2}\.\d{4})", text)
    apps = re.findall(r"Заявка\s*№\s*(\d+)", text, re.I)
    sheet = re.search(
        r"(\d{2}\.\d{2}\.\d{4})\s+(\d{2}\.\d{2}\.\d{4})\s+(\d{2}\.\d{2}\.\d{4})",
        text,
    )
    timesheet = (sheet.group(2), sheet.group(3)) if sheet else None
    return Primary(
        kind, number, dated.group(1) if dated else None, amount, page, page,
        currency.group(1) if currency else None,
        invoice.group(1) if invoice else None,
        rate.group(1) if rate else None,
        purpose, cert_date.group(1) if cert_date else None, apps, timesheet, text, document,
    )


def _close(tables: list[Table], current: Table | None) -> Table | None:
    if current and (current.rows or current.amounts or current.total is not None):
        tables.append(current)
    return None


_PRIMARY_TITLE = re.compile(
    r"(?:Счет-фактура|Платежное поручение|Бухгалтерская справка|Письмо|ТАБЕЛЬ)\s*№\s*[A-Za-zА-Яа-я0-9-]+|Продолжение\s*№\s*[A-Za-zА-Яа-я0-9-]+",
    re.I,
)


def _primaries_on(page_text: str, page: int, document: str) -> list[Primary]:
    marks = list(_PRIMARY_TITLE.finditer(page_text))
    found = []
    for index, mark in enumerate(marks):
        end = marks[index + 1].start() if index + 1 < len(marks) else len(page_text)
        primary = _primary(page_text[mark.start() : end], page, document)
        if primary:
            found.append(primary)
    return found


def _consume_table(doc: Doc, tables: list[Table]) -> None:
    current: Table | None = None
    stopped = False
    for page_number, paragraph in _paragraphs(doc):
        line = paragraph.strip()
        if not line:
            continue
        if _PRIMARY_TITLE.search(line):
            current = _close(tables, current)
            stopped = True
            continue
        if stopped:
            continue
        if re.search(r"Фактические затраты", line, re.I):
            current = _close(tables, current)
            current = Table("actual", document=doc.name)
            continue
        if re.search(r"Расчет штатных затрат", line, re.I):
            current = _close(tables, current)
            current = Table("sheet", document=doc.name)
            continue
        if re.search(r"Позиции акта", line, re.I):
            current = _close(tables, current)
            current = Table("act", document=doc.name)
            continue
        if line.lower().startswith("калькуляция"):
            current = _close(tables, current)
            current = Table("calc", document=doc.name)
            continue
        total = re.search(rf"Итого(?:\s+стоимость(?:\s*\(с НДС\))?)?\s+({MONEY})", _norm(line), re.I)
        if total and current is not None and "пункт" not in line.lower():
            value = money(total.group(1))
            current.totals += 1
            if current.total is None:
                current.total = value
                current.quote = line.strip()
            continue
        if current is None or current.total is not None:
            continue
        work = _work(line, doc.name, page_number)
        if work:
            current.rows.append(work)
            continue
        if current.name == "sheet":
            plain = re.search(rf"^(.+?)\s+({MONEY})$", _norm(line))
            if plain and "прибыл" not in plain.group(1).lower() and "%" not in plain.group(1):
                value = money(plain.group(2))
                if value is not None:
                    current.amounts.append(value)
    _close(tables, current)


def _scan_contract(graph: Graph, doc: Doc) -> None:
    mode = ""
    for page, raw in _paragraphs(doc):
        line = _norm(raw)
        if not line:
            continue
        if re.search(r"Калькуляция", line, re.I) and "пункт" not in line.lower():
            mode = "calc"
            continue
        if re.search(r"Техническое задание", line, re.I):
            mode = "tz"
            continue
        if re.search(r"Регламент", line, re.I):
            mode = "reg"
            continue
        if mode == "calc":
            if line.lower().startswith("итого"):
                total = re.search(rf"({MONEY})", line)
                value = money(total.group(1)) if total else None
                graph.tables.append(Table(
                    "calc", rows=list(graph.calc), total=value, totals=1,
                    quote=raw, document=doc.name,
                ))
                mode = ""
                continue
            work = _work(line, doc.name, page)
            if work:
                graph.calc.append(work)
            continue
        if mode == "tz":
            point = re.search(rf"Пункт\s+({ITEM_ID})", line, re.I)
            if point:
                graph.tz_ids.add(point.group(1))
                graph.tz_quote[point.group(1)] = line
            deadline = re.search(rf"Пункт\s+({ITEM_ID}).*в течение\s+(\d+)\s+дней", line, re.I)
            if deadline:
                graph.deadlines[deadline.group(1)] = int(deadline.group(2))
            mount = re.search(rf"Монтажные работы пункта\s+({ITEM_ID}):\s*(\d{{2}}\.\d{{2}}\.\d{{4}})", line, re.I)
            if mount:
                graph.mount_dates[mount.group(1)] = mount.group(2)
        if mode == "reg":
            if "утверждаю" in line.lower() and "титул" in line.lower():
                graph.title_required = True
                graph.title_clause = line
            if "нумерац" in line.lower() and "техническ" in line.lower():
                graph.numbering_required = True
            photo = re.search(rf"Пункт\s+({ITEM_ID}):\s*(фотоматериал|иллюстрировать)", line, re.I)
            if photo:
                graph.photo_required.add(photo.group(1))
                graph.photo_clause[photo.group(1)] = line
    opened = re.search(r"Дата договора:\s*(\d{2}\.\d{2}\.\d{4})", doc.text)
    if opened:
        graph.contract_date = opened.group(1)
    price = re.search(rf"Цена договора составляет\s+({MONEY})", doc.text, re.I)
    if price:
        graph.effective_price = money(price.group(1))


def _scan_addendum(graph: Graph, doc: Doc) -> None:
    price = re.search(rf"Цена договора составляет\s+({MONEY})", doc.text, re.I)
    if price:
        graph.effective_price = money(price.group(1))
    for moved in re.findall(rf"Пункт\s+({ITEM_ID}):\s*срок перенесен", doc.text, re.I):
        graph.moved.add(moved)


def _scan_report(graph: Graph, doc: Doc) -> None:
    graph.report_name = doc.name
    graph.title_report = "УТВЕРЖДАЮ" in doc.text
    for page_no, raw in _paragraphs(doc):
        line = _norm(raw)
        point = re.search(rf"(?:^Пункт\s+|Фото пункта\s+)({ITEM_ID})", line, re.I)
        if point and line.lower().startswith("пункт"):
            graph.report_points.add(point.group(1))
        photo = re.search(rf"Фото пункта\s+({ITEM_ID})(?:\s+(\d{{2}}\.\d{{2}}\.\d{{4}}))?", line, re.I)
        if photo:
            graph.photos.add(photo.group(1))
            graph.report_points.add(photo.group(1))
            if photo.group(2):
                graph.photo_dates[photo.group(1)] = photo.group(2)
        phrase = re.search(r"в\s+([а-яё]+)\s+осуществлено", line, re.I)
        if phrase:
            named = month_of(phrase.group(1))
            if named:
                graph.phrases.append((named, line))
    for page in doc.pages:
        flat = _norm(page.text)
        for clock in re.finditer(r"(?<![\d.])(\d{1,2}:\d{2,3})(?!\d)", flat):
            graph.clocks.append((clock.group(1), doc.name, page.number, flat))
    period = _period_pair(doc.text)
    if graph.period is None and period and "фактический" not in doc.text.lower():
        graph.period = period


def _scan_act(graph: Graph, doc: Doc) -> None:
    labeled = re.search(
        r"за период с\s+(\d{2}\.\d{2}\.\d{4})\s+по\s+(\d{2}\.\d{2}\.\d{4})",
        doc.text,
        re.I,
    )
    if labeled:
        graph.period = labeled.group(1), labeled.group(2)
    actual = re.search(
        r"Фактический срок оказания услуг с\s+(\d{2}\.\d{2}\.\d{4})\s+по\s+(\d{2}\.\d{2}\.\d{4})",
        doc.text,
        re.I,
    )
    if actual:
        graph.act_actual = actual.group(1), actual.group(2)
        graph.act_actual_quote = _norm(actual.group(0))
    payable = re.search(rf"к уплате Исполнителю:\s*({MONEY})", doc.text, re.I)
    if payable:
        graph.payable = money(payable.group(1))
    stated = re.search(rf"Предусмотрено договором:\s*({MONEY})", doc.text, re.I)
    if stated:
        graph.stated_price = money(stated.group(1))
    denied = re.search(
        rf"не подтвержден\w*\s+расходы на сумму\s+({MONEY}).{{0,80}}?по пункту\s+({ITEM_ID})",
        _norm(doc.text),
        re.I,
    )
    if denied:
        amount = money(denied.group(1))
        if amount is not None:
            graph.unconfirmed = amount, denied.group(2)
    if re.search(r"Комплекс услуг", doc.text, re.I) and not re.search(r"пункт\s+\d", doc.text, re.I):
        graph.act_lines = 1
    else:
        graph.act_lines = sum(1 for _, line in _lines(doc) if _work(line, doc.name, 0))


def _scan_invoice(graph: Graph, doc: Doc) -> None:
    total = re.search(rf"Всего к оплате:\s*({MONEY})", doc.text, re.I)
    if total:
        graph.invoice_total = money(total.group(1))
    named = re.search(r"Месяц услуг:\s*([а-яё]+)", doc.text, re.I)
    if named:
        graph.invoice_month = month_of(named.group(1))
        graph.invoice_quote = _norm(named.group(0))


def _scan_upd(graph: Graph, doc: Doc) -> None:
    points = sum(1 for _, line in _lines(doc) if _work(line, doc.name, 0))
    if points:
        graph.upd_lines = points
    elif re.search(r"Комплекс услуг", doc.text, re.I):
        graph.upd_lines = 1


def _attach_continuations(primaries: list[Primary]) -> list[Primary]:
    owned = [item for item in primaries if item.kind != "cont"]
    for item in primaries:
        if item.kind != "cont":
            continue
        for host in owned:
            if host.number == item.number and item.page == host.end_page + 1:
                host.end_page = item.page
    return owned


def read_graph(bundle: Bundle) -> Graph:
    graph = Graph()
    _scan_contract(graph, bundle.contract)
    if bundle.addendum:
        _scan_addendum(graph, bundle.addendum)
    act = bundle.by_role("act")
    finance = bundle.by_role("finance")
    report = bundle.by_role("substantive")
    invoice = bundle.by_role("invoice")
    upd = bundle.by_role("upd")
    if finance:
        graph.finance_name = finance.name
        graph.finance_text = finance.text
        graph.title_finance = "УТВЕРЖДАЮ" in finance.text
        _consume_table(finance, graph.tables)
        found: list[Primary] = []
        for page in finance.pages:
            found.extend(_primaries_on(page.text, page.number, finance.name))
        graph.primaries = _attach_continuations(found)
    if act:
        _scan_act(graph, act)
        _consume_table(act, graph.tables)
    elif report:
        graph.period = _period_pair(report.text) or graph.period
    if report:
        _scan_report(graph, report)
        if graph.period is None:
            graph.period = _period_pair(report.text)
    if invoice:
        _scan_invoice(graph, invoice)
    if upd:
        _scan_upd(graph, upd)
    if finance and graph.period is None:
        graph.period = _period_pair(finance.text)
    _absorb_plane(graph, bundle)
    return graph


def _absorb_plane(graph: Graph, bundle: Bundle) -> None:
    """Ячейки с ролью колонки заполняют узлы, которые строковый разбор не собрал."""
    docs = [bundle.contract, *bundle.docs]
    if bundle.addendum is not None:
        docs.append(bundle.addendum)
    seen: set[int] = set()
    for doc in docs:
        if doc is None or id(doc) in seen:
            continue
        seen.add(id(doc))
        try:
            points = read_plane(doc)
        except Exception:
            continue
        graph.points.extend(points)
        useful_actual = any(
            table.name == "actual" and sum(row.amount is not None for row in table.rows) >= 2
            for table in graph.tables
        )
        if doc.role == "finance" and not useful_actual:
            built = cost_table(points, "finance")
            if built is not None:
                graph.tables = [
                    table for table in graph.tables
                    if table.name != "actual"
                ]
                graph.tables.append(Table(
                    "actual", rows=[_as_work(row, doc.name) for row in built.rows],
                    total=built.total, totals=1 if built.total is not None else 0,
                    quote=built.quote or doc.name, document=doc.name,
                ))
        if doc.role == "act" and not any(table.name == "act" and table.rows for table in graph.tables):
            built = cost_table(points, "act")
            if built is not None:
                graph.tables.append(Table(
                    "act", rows=[_as_work(row, doc.name) for row in built.rows],
                    total=built.total, totals=1 if built.total is not None else 0,
                    quote=built.quote or doc.name, document=doc.name,
                ))
        if doc.role == "invoice" and graph.invoice_total is None:
            total, quote = invoice_total(points)
            if total is not None:
                graph.invoice_total = total
                graph.invoice_quote = quote or graph.invoice_quote
            if graph.invoice_month is None:
                named, quote = service_month(points)
                if named is not None:
                    graph.invoice_month = named
                    graph.invoice_quote = quote
    if graph.payable is None:
        payable = money_near(graph.points, "уплат")
        if payable is not None:
            graph.payable = payable
    if graph.act_actual is None:
        period = spoken_period(graph.points)
        if period is not None:
            graph.act_actual = period[0], period[1]
            graph.act_actual_quote = period[2]


def _as_work(row, document: str) -> Work:
    return Work(
        row.id, row.name, row.qty, row.price, row.amount, row.amount,
        row.id, row.cited_page, row.doc_no, row.doc_date, None,
        row.quote, document, row.page,
    )
