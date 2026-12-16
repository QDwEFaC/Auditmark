"""Когорница: разность двух прочитанных значений одного основания.

Ноль находкой не является. Исключения R8, R17, R20 и R21 записаны в сравнении.
Суммы, даты и имена конкретных комплектов сюда не входят.
"""

from __future__ import annotations

import re
from datetime import date

from experiments.morphism.graph import Graph, Primary, Work, read_graph
from experiments.morphism.read import Bundle
from experiments.morphism.textutil import MONTH_NAME, clip, mkey, money, month_of

SALARY = ("заработн", "единый налоговый", "ндфл")


def _as_date(value: str) -> date:
    day, month, year = (int(part) for part in value.split("."))
    return date(year, month, day)


def _month_name(number: int | None) -> str:
    if number is None:
        return ""
    return MONTH_NAME.get(number, str(number))


def coboundaries(bundle: Bundle) -> tuple[list[dict], list[dict]]:
    graph = read_graph(bundle)
    findings: list[dict] = []
    edges: list[dict] = []

    def emit(rule: str, key: dict, quote: str, document: str, page: int | None, note: str, left: str, right: str, value: float) -> None:
        findings.append({
            "rule": rule,
            "key": {name: str(item) for name, item in key.items()},
            "quote": clip(quote, quote[:40] if quote else ""),
            "page": page,
            "document": document,
            "note": note,
        })
        edges.append({
            "kind": "coboundary",
            "rule": rule,
            "left": left,
            "right": right,
            "value": value,
            "note": note,
        })

    _totals(graph, emit)
    _periods(graph, emit)
    _quantities(graph, emit)
    _citations(graph, emit)
    _amounts(graph, emit)
    _invoice(graph, emit)
    _unconfirmed(graph, emit)
    _deadlines(graph, emit)
    _percents(graph, emit)
    _clocks(graph, emit)
    _regulation(graph, emit)
    _lines(graph, emit)
    _price(graph, emit)
    _currency(graph, emit)
    _photos(graph, emit)
    _numbers(graph, emit)
    return findings, edges


def _finance_rows(graph: Graph) -> list[Work]:
    rows = []
    for table in graph.tables:
        if table.name == "actual":
            rows.extend(table.rows)
    return rows


def _totals(graph: Graph, emit) -> None:
    for table in graph.tables:
        if table.totals != 1 or table.total is None:
            continue
        parts = [row.amount for row in table.rows if row.amount is not None]
        parts.extend(table.amounts)
        if not parts:
            continue
        got = round(sum(parts), 2)
        delta = round(abs(got - table.total), 2)
        if delta > 1:
            emit(
                "R5",
                {"table": table.name, "rows": mkey(got), "total": mkey(table.total)},
                table.quote, table.document, None,
                "итог таблицы не равен сумме ее строк",
                f"table:{table.name}:rows", f"table:{table.name}:total", delta,
            )


def _package_month(graph: Graph) -> int | None:
    if not graph.period:
        return None
    return int(graph.period[0].split(".")[1])


def _periods(graph: Graph, emit) -> None:
    month = _package_month(graph)
    if month is None or not graph.period:
        return
    package = f"{graph.period[0]}-{graph.period[1]}"
    if graph.act_actual:
        stated = f"{graph.act_actual[0]}-{graph.act_actual[1]}"
        stated_month = int(graph.act_actual[0].split(".")[1])
        if stated_month != month:
            emit(
                "R8", {"kind": "act-period", "stated": stated, "package": package},
                graph.act_actual_quote, graph.finance_name or "", None,
                "фактический срок не совпал с периодом комплекта",
                "act:actual", "package:period", abs(stated_month - month),
            )
    for named, line in graph.phrases:
        if named != month:
            emit(
                "R8", {"kind": "phrase", "stated": _month_name(named), "package": _month_name(month)},
                line, graph.report_name, None,
                "фраза называет другой месяц услуги",
                "report:phrase", "package:period", abs(named - month),
            )
    if graph.invoice_month and graph.invoice_month != month:
        emit(
            "R8",
            {"kind": "invoice-month", "stated": _month_name(graph.invoice_month), "package": _month_name(month)},
            graph.invoice_quote, graph.finance_name, None,
            "месяц услуг в счете не совпал с периодом комплекта",
            "invoice:month", "package:period", abs(graph.invoice_month - month),
        )
    for primary in graph.primaries:
        if primary.timesheet:
            start, end = primary.timesheet
            named = int(start.split(".")[1])
            if named != month:
                emit(
                    "R8",
                    {"kind": "timesheet", "stated": f"{start}-{end}", "package": package},
                    primary.quote, primary.document, primary.page,
                    "табель закрывает другой месяц",
                    "timesheet:period", "package:period", abs(named - month),
                )
        if not primary.purpose:
            continue
        if any(word in primary.purpose.lower() for word in SALARY):
            continue
        named = month_of(primary.purpose)
        if named and named != month:
            emit(
                "R8",
                {"kind": "payment", "stated": _month_name(named), "package": _month_name(month)},
                primary.quote, primary.document, primary.page,
                "назначение платежа называет другой месяц",
                f"payment:{primary.number}", "package:period", abs(named - month),
            )


def _quantities(graph: Graph, emit) -> None:
    act = next((table for table in graph.tables if table.name == "act"), None)
    if act is None:
        return
    finance = {row.id: row for row in _finance_rows(graph)}
    for row in act.rows:
        other = finance.get(row.id)
        if other is None or row.qty is None or other.qty is None:
            continue
        if row.qty != other.qty:
            emit(
                "R9",
                {"work": row.id, "act_qty": str(row.qty), "finance_qty": str(other.qty)},
                row.quote, row.document, row.page,
                "количество одной работы за период разошлось",
                f"act:{row.id}:qty", f"finance:{row.id}:qty", abs(row.qty - other.qty),
            )


def _span(primaries: list[Primary], number: str) -> tuple[int, int] | None:
    for primary in primaries:
        if primary.number == number:
            return primary.page, primary.end_page
    return None


def _on_page(primaries: list[Primary], page: int) -> Primary | None:
    for primary in primaries:
        if primary.page <= page <= primary.end_page:
            return primary
    return None


def _citations(graph: Graph, emit) -> None:
    if not graph.primaries:
        return
    for row in _finance_rows(graph):
        if row.doc_no and row.cited_page:
            span = _span(graph.primaries, row.doc_no)
            host = _on_page(graph.primaries, row.cited_page)
            resolved = span is not None and span[0] <= row.cited_page <= span[1]
            if not resolved and not (span is None and host is None):
                emit(
                    "R10",
                    {
                        "kind": "requisites",
                        "work": row.id,
                        "cited_page": str(row.cited_page),
                        "found_page": "" if span is None else str(span[0]),
                        "cited_no": row.doc_no,
                        "found_no": "" if host is None else host.number,
                    },
                    row.quote, row.document, row.page,
                    "ссылка строки не указывает на названный документ",
                    f"finance:{row.id}", f"primary:{row.doc_no}", 1,
                )
        if row.cert_date:
            cert = next((item for item in graph.primaries if item.cert_date), None)
            if cert and cert.cert_date and cert.cert_date != row.cert_date:
                emit(
                    "R10",
                    {"kind": "certificate", "work": row.id, "cited": row.cert_date, "found": cert.cert_date},
                    cert.quote, cert.document, cert.page,
                    "дата справки в строке и на бланке разная",
                    f"finance:{row.id}:certificate", "certificate:date", 1,
                )
    for cert in graph.primaries:
        distinct = list(dict.fromkeys(cert.applications))
        if len(distinct) >= 2:
            emit(
                "R10",
                {"kind": "application", "header": distinct[0], "body": distinct[1]},
                cert.quote, cert.document, cert.page,
                "в одной справке разные номера заявки",
                "certificate:header", "certificate:body", 1,
            )


def _amounts(graph: Graph, emit) -> None:
    by_no = {item.number: item for item in graph.primaries}
    for row in _finance_rows(graph):
        if not row.doc_no or row.amount is None:
            continue
        if row.cited_page:
            span = _span(graph.primaries, row.doc_no)
            if span is None or not (span[0] <= row.cited_page <= span[1]):
                continue
        primary = by_no.get(row.doc_no)
        if primary is None or primary.amount is None:
            continue
        delta = round(abs(row.amount - primary.amount), 2)
        if delta > 1:
            emit(
                "R11",
                {"work": row.id, "row": mkey(row.amount), "primary": mkey(primary.amount)},
                row.quote, row.document, row.page,
                "сумма строки и сумма первичного документа разошлись",
                f"finance:{row.id}:amount", f"primary:{row.doc_no}:amount", delta,
            )


def _invoice(graph: Graph, emit) -> None:
    if graph.invoice_total is None or graph.payable is None:
        return
    delta = round(abs(graph.invoice_total - graph.payable), 2)
    if delta > 1:
        emit(
            "R12",
            {"invoice": mkey(graph.invoice_total), "payable": mkey(graph.payable)},
            graph.finance_text or str(graph.invoice_total), graph.finance_name, None,
            "счет заказчику не равен сумме к оплате по акту",
            "invoice:total", "act:payable", delta,
        )


def _unconfirmed(graph: Graph, emit) -> None:
    if not graph.unconfirmed:
        return
    amount, cited = graph.unconfirmed
    price = next((item.price for item in graph.calc if item.id == cited), None)
    if price is None:
        return
    delta = round(abs(amount - price), 2)
    if delta > 1:
        emit(
            "R13",
            {"cited": cited, "amount": mkey(amount), "price": mkey(price)},
            graph.finance_text or cited, graph.finance_name, None,
            "названная сумма не равна цене указанного пункта",
            f"act:item-{cited}", f"calc:{cited}:price", delta,
        )


def _deadlines(graph: Graph, emit) -> None:
    if not graph.period or not graph.contract_date:
        return
    start = _as_date(graph.period[0])
    opened = _as_date(graph.contract_date)
    present = {row.id for row in _finance_rows(graph)}
    for work, days in graph.deadlines.items():
        if work in graph.moved or work not in present:
            continue
        if (start - opened).days > days:
            emit(
                "R14", {"work": work},
                graph.finance_text, graph.finance_name, None,
                "работа периода позже срока пункта постановки",
                f"tz:{work}:deadline", "package:period", (start - opened).days - days,
            )


def _percents(graph: Graph, emit) -> None:
    lines = [line.strip() for line in graph.finance_text.splitlines() if line.strip()]
    for index, line in enumerate(lines):
        match = re.search(
            r"([А-Яа-яЁёA-Za-z]{4,})\s*\((\d+(?:[.,]\d+)?)%\)\s+(\d{1,3}(?: \d{3})*\.\d{2}|\d+\.\d{2})",
            line,
        )
        if not match or index == 0:
            continue
        stated = money(match.group(3))
        base_values = []
        for raw in re.findall(r"\d{1,3}(?: \d{3})*\.\d{2}|\d+\.\d{2}", lines[index - 1]):
            value = money(raw)
            if value is not None:
                base_values.append(value)
        if stated is None or not base_values:
            continue
        percent = float(match.group(2).replace(",", "."))
        expected = round(base_values[-1] * percent / 100, 2)
        delta = round(abs(stated - expected), 2)
        if delta > 1:
            emit(
                "R15", {"stated": mkey(stated), "expected": mkey(expected)},
                line, graph.finance_name, None,
                "написанный процент не равен умножению",
                "finance:percent", "finance:base", delta,
            )


def _clocks(graph: Graph, emit) -> None:
    for raw, document, page, source in graph.clocks:
        hour, minute = raw.split(":", 1)
        if int(hour) > 23 or int(minute) > 59 or len(minute) != 2:
            emit(
                "R16", {"time": raw},
                source, document, page,
                "такого времени суток не бывает",
                "report:clock", "scale:time", 1,
            )


def _regulation(graph: Graph, emit) -> None:
    if graph.title_required and graph.report_name and not graph.title_report:
        emit(
            "R18", {"kind": "title", "document": "substantive"},
            graph.title_clause, graph.report_name, 1,
            "титул отчета без блока, которого требует регламент договора",
            "regulation:title", "report:title", 1,
        )
    if graph.title_required and graph.finance_name and not graph.title_finance:
        emit(
            "R18", {"kind": "title", "document": "finance"},
            graph.title_clause, graph.finance_name, 1,
            "титул финансового отчета без блока, которого требует регламент договора",
            "regulation:title", "finance:title", 1,
        )
    if graph.numbering_required:
        for missing in sorted(graph.tz_ids - graph.report_points):
            emit(
                "R18", {"kind": "numbering", "point": missing},
                graph.tz_quote.get(missing, missing), graph.report_name, None,
                "в отчете нет пункта постановки, которого требует нумерация",
                f"tz:{missing}", "report:headings", 1,
            )


def _lines(graph: Graph, emit) -> None:
    count = len(graph.calc)
    if count < 2:
        return
    if graph.act_lines == 1:
        emit(
            "R19", {"kind": "act", "lines": "1", "calc_lines": str(count)},
            graph.finance_text or "акт", graph.finance_name, None,
            "строки акта не повторяют калькуляцию",
            "act:lines", "calc:lines", count - 1,
        )
    if graph.upd_lines == 1:
        emit(
            "R19", {"kind": "upd", "lines": "1", "calc_lines": str(count)},
            graph.finance_text or "упд", graph.finance_name, None,
            "строки УПД не повторяют калькуляцию",
            "upd:lines", "calc:lines", count - 1,
        )


def _price(graph: Graph, emit) -> None:
    if graph.stated_price is None or graph.effective_price is None:
        return
    delta = round(abs(graph.stated_price - graph.effective_price), 2)
    if delta > 1:
        emit(
            "R21",
            {"stated": mkey(graph.stated_price), "effective": mkey(graph.effective_price)},
            graph.finance_text or "", graph.finance_name, None,
            "сумма акта сверена не с действующей ценой договора",
            "act:price", "contract:price", delta,
        )


def _currency(graph: Graph, emit) -> None:
    for primary in graph.primaries:
        if not primary.currency or primary.currency == "RUB":
            continue
        invoice_date = primary.invoice_date or primary.date
        if not invoice_date:
            continue
        if primary.rate_date != invoice_date:
            emit(
                "R22", {"invoice_date": invoice_date},
                primary.quote, primary.document, primary.page,
                "валютный расход без курса Банка России на дату счета",
                f"primary:{primary.number}:currency", f"rate:{invoice_date}", 1,
            )


def _photos(graph: Graph, emit) -> None:
    for point in sorted(graph.photo_required - graph.photos):
        emit(
            "R23", {"point": point},
            graph.photo_clause.get(point, point), graph.report_name, None,
            "регламент требует фотографию пункта, в отчете ее нет",
            f"regulation:{point}:photo", f"report:{point}:photo", 1,
        )
    for point, shot in graph.photo_dates.items():
        mount = graph.mount_dates.get(point)
        if mount and _as_date(shot) < _as_date(mount):
            emit(
                "R23", {"point": point, "date": shot},
                f"Фото пункта {point} {shot}", graph.report_name, None,
                "дата фотографии раньше начала работ по пункту",
                f"photo:{point}", f"tz:{point}:mount", 1,
            )


def _numbers(graph: Graph, emit) -> None:
    for row in _finance_rows(graph):
        if row.printed and row.printed != row.id:
            emit(
                "R24", {"printed": row.printed, "calc": row.id},
                row.quote, row.document, row.page,
                "номер строки не равен пункту калькуляции",
                f"finance:{row.id}:printed", f"calc:{row.id}", 1,
            )
