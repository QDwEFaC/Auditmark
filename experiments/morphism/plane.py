"""Плоскость страницы: слово и ячейка с местом, ролью колонки и каноническим значением.

Роль берется из заголовка колонки, а не из фиксированной фразы в строке работы.
Кобграница по-прежнему считается отдельно, по уже прочитанным значениям.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import pdfplumber

from experiments.morphism.read import Doc
from experiments.morphism.textutil import money, month_of

ITEM_ID = re.compile(r"^\d+(?:\.\d+)*$")
MONEY_CELL = re.compile(r"\d{1,3}(?:[ \u00a0]\d{3})+(?:[.,]\d{2})|\d+[.,]\d{2}")
BARE_INT = re.compile(r"^\d+$")
DOC_NO = re.compile(r"№\s*([0-9A-Za-zА-Яа-я][0-9A-Za-zА-Яа-я\-/]{1,})")
DOC_DATE = re.compile(r"от\s+(\d{2}\.\d{2}\.\d{2,4})")
MONEY_TOKEN = re.compile(r"(\d{1,3}(?: \d{3})+|\d+)(?:[.,]\d{2})?")
SPOKEN = re.compile(r"[«\"]?(\d{1,2})[»\"]?\s+([а-яё]+)\s+(\d{4})", re.I)


@dataclass
class Point:
    document: str
    page: int
    x: float
    y: float
    text: str
    value: float | None
    role: str
    row_id: str
    section: str
    quote: str


@dataclass
class PlaneRow:
    id: str
    name: str
    qty: int | None
    price: float | None
    amount: float | None
    cited_page: int | None
    doc_no: str | None
    doc_date: str | None
    quote: str
    page: int


@dataclass
class PlaneTable:
    rows: list[PlaneRow] = field(default_factory=list)
    total: float | None = None
    quote: str = ""


def read_plane(doc: Doc) -> list[Point]:
    if doc.path is None or not doc.path.exists():
        return []
    found: list[Point] = []
    with pdfplumber.open(str(doc.path)) as pdf:
        for number, page in enumerate(pdf.pages, 1):
            found.extend(_word_points(page, number, doc.name))
            found.extend(_table_points(page, number, doc.name))
    return found


def cost_table(points: list[Point], kind: str) -> PlaneTable | None:
    """Таблица затрат: есть наименование, количество и две стороны, план и факт."""
    grouped = _grids(points)
    chosen = []
    for grid in grouped:
        roles = {point.role for point in grid}
        names = any(point.role == "name" and point.section != "fact" for point in grid)
        qty = any(point.role.endswith("qty") for point in grid)
        fact = any(point.section == "fact" and point.role.endswith(("qty", "amount", "price")) for point in grid)
        plan = any(point.section == "plan" for point in grid)
        if kind == "finance" and names and qty and fact and plan:
            chosen.append(grid)
        elif kind == "act" and names and qty and fact:
            chosen.append(grid)
    if not chosen:
        return None
    table = PlaneTable()
    for grid in chosen:
        rows, total, quote = _rows(grid, kind)
        table.rows.extend(rows)
        if table.total is None and total is not None:
            table.total = total
            table.quote = quote
    if len(table.rows) < 2:
        return None
    return table


def invoice_total(points: list[Point]) -> tuple[float | None, str]:
    named = money_near(points, "всего")
    if named is not None:
        return named, "всего к оплате"
    amounts = [
        point for point in points
        if point.role == "amount" and point.value is not None and point.row_id
    ]
    if len(amounts) == 1:
        return amounts[0].value, amounts[0].quote
    return None, ""


def service_month(points: list[Point]) -> tuple[int | None, str]:
    texts = [point.text for point in points if point.role == "name"]
    texts.extend(" ".join(point.text for point in line) for line in _lines(points))
    for text in texts:
        low = text.lower().replace("ё", "е")
        match = re.search(r"(?<![а-яе])за\s+([а-яе]+)", low)
        if not match:
            continue
        named = month_of(match.group(1))
        if named:
            return named, text
    return None, ""


def money_near(points: list[Point], stem: str) -> float | None:
    for line in _lines(points):
        text = " ".join(point.text for point in line)
        low = text.lower().replace("ё", "е")
        if stem not in low:
            continue
        after = low.split(stem, 1)[1]
        match = MONEY_TOKEN.search(after)
        if not match:
            continue
        value = money(match.group(0))
        if value is not None and value >= 100:
            return value
    return None


def spoken_period(points: list[Point]) -> tuple[str, str, str] | None:
    for line in _lines(points):
        text = " ".join(point.text for point in line)
        low = text.lower().replace("ё", "е")
        if "фактическ" not in low or "срок" not in low:
            continue
        found = []
        for match in SPOKEN.finditer(text):
            month = month_of(match.group(2))
            if month is None:
                continue
            found.append(f"{int(match.group(1)):02d}.{month:02d}.{match.group(3)}")
        if len(found) >= 2:
            return found[0], found[1], text
    return None


def _word_points(page, number: int, document: str) -> list[Point]:
    found = []
    for word in page.extract_words() or []:
        text = str(word.get("text") or "").strip()
        if not text:
            continue
        found.append(Point(
            document, number, float(word.get("x0") or 0), float(word.get("top") or 0),
            text, _loose_number(text), "", "", "", text,
        ))
    return found


def _table_points(page, number: int, document: str) -> list[Point]:
    found = []
    for table in page.find_tables() or []:
        rows = table.extract() or []
        if not rows:
            continue
        height = _header_end(rows)
        sections = _sections(rows[:height] or rows[:1])
        roles = _roles(rows[:height], sections)
        for index, row in enumerate(rows):
            cells = [_cell(cell) for cell in row]
            if index < height or _is_index_row(cells):
                continue
            quote = " ".join(cell for cell in cells if cell)
            if _is_total(cells):
                row_id = "итого"
            else:
                row_id = _row_id(cells)
                if not row_id or not _looks_like_data(cells):
                    continue
            for column, cell in enumerate(cells):
                if not cell:
                    continue
                role = roles[column] if column < len(roles) else ""
                section = sections[column] if column < len(sections) else ""
                value = _cell_value(cell, role)
                box = _box(table, index, column)
                found.append(Point(
                    document, number, box[0], box[1], cell, value, role, row_id, section, quote,
                ))
    return found


def _grids(points: list[Point]) -> list[list[Point]]:
    pages: dict[int, list[Point]] = {}
    for point in points:
        if point.role and point.row_id:
            pages.setdefault(point.page, []).append(point)
    return [page_points for page_points in pages.values() if page_points]


def _rows(points: list[Point], kind: str) -> tuple[list[PlaneRow], float | None, str]:
    by_id: dict[str, list[Point]] = {}
    for point in points:
        by_id.setdefault(point.row_id, []).append(point)
    rows = []
    total = None
    total_quote = ""
    for row_id, group in by_id.items():
        if row_id == "итого":
            total, total_quote = _total(group, kind)
            continue
        name = _text(group, "name", skip_fact=True)
        qty = _qty(group, kind)
        price = _amount_role(group, "price", kind)
        amount = _amount_role(group, "amount", kind)
        page_no = _cite_page(group)
        requisites = _text(group, "requisites", skip_fact=False)
        doc_no, doc_date = _doc_ref(requisites)
        quote = name or group[0].quote
        rows.append(PlaneRow(
            row_id, name, qty, price, amount, page_no, doc_no, doc_date, quote, group[0].page,
        ))
    return rows, total, total_quote


def _qty(group: list[Point], kind: str) -> int | None:
    fact = [point for point in group if point.role == "fact_qty"]
    if fact and kind == "act":
        value = fact[0].value
        return int(value) if value is not None else None
    for point in group:
        if point.role.endswith("qty") and point.value is not None:
            return int(point.value)
    return None


def _amount_role(group: list[Point], base: str, kind: str) -> float | None:
    fact = [point.value for point in group if point.role == f"fact_{base}" and point.value is not None]
    if fact and (kind == "act" or base == "amount"):
        return fact[0]
    if kind == "act" and base == "amount" and any(point.role == "fact_amount" for point in group):
        return None
    for point in group:
        if point.role.endswith(base) and point.value is not None and not point.role.startswith("fact_"):
            return point.value
    return None


def _total(group: list[Point], kind: str) -> tuple[float | None, str]:
    fact = [point for point in group if point.role == "fact_amount" and point.value is not None]
    if fact:
        return fact[0].value, fact[0].quote
    if kind == "act":
        return None, ""
    plain = [point for point in group if point.role.endswith("amount") and point.value is not None]
    if len(plain) == 1:
        return plain[0].value, plain[0].quote
    return None, ""


def _text(group: list[Point], role: str, skip_fact: bool) -> str:
    for point in group:
        if point.role != role:
            continue
        if skip_fact and point.section == "fact":
            continue
        return point.text
    return ""


def _cite_page(group: list[Point]) -> int | None:
    for point in group:
        if point.role == "page" and point.value is not None and point.value < 500:
            return int(point.value)
    return None


def _doc_ref(text: str) -> tuple[str | None, str | None]:
    number = DOC_NO.search(text)
    dated = DOC_DATE.search(text)
    year = None
    if dated:
        raw = dated.group(1)
        if len(raw) == 8:
            day, month, yy = raw.split(".")
            raw = f"{day}.{month}.20{yy}"
        year = raw
    return (number.group(1) if number else None), year


def _lines(points: list[Point]) -> list[list[Point]]:
    words = [point for point in points if not point.role]
    words.sort(key=lambda point: (point.page, point.y, point.x))
    lines: list[list[Point]] = []
    for point in words:
        if lines and lines[-1][0].page == point.page and abs(point.y - lines[-1][0].y) <= 2:
            lines[-1].append(point)
        else:
            lines.append([point])
    return lines


def _header_end(rows: list[list]) -> int:
    for index, row in enumerate(rows):
        cells = [_cell(cell) for cell in row]
        if _is_index_row(cells):
            continue
        if _row_id(cells) and _looks_like_data(cells):
            return index
    return len(rows)


def _sections(rows: list[list]) -> list[str]:
    width = max((len(row) for row in rows), default=0)
    section = [""] * width
    for row in rows:
        carry = ""
        for column in range(width):
            text = _cell(row[column]) if column < len(row) else ""
            low = text.lower().replace("ё", "е")
            if "факт" in low:
                carry = "fact"
            elif any(word in low for word in ("калькул", "смет", "спецификац", "предусмотр", "договор")):
                carry = "plan"
            if carry and column < width:
                section[column] = carry
    return section


def _roles(rows: list[list], sections: list[str]) -> list[str]:
    width = max((len(row) for row in rows), default=0)
    roles = []
    for column in range(width):
        header = " ".join(_cell(row[column]) if column < len(row) else "" for row in rows)
        base = _base_role(header)
        section = sections[column] if column < len(sections) else ""
        if base in {"qty", "price", "amount"} and section:
            roles.append(f"{section}_{base}")
        else:
            roles.append(base)
    return roles


def _base_role(header: str) -> str:
    low = header.lower().replace("ё", "е")
    if "наимен" in low:
        return "name"
    if "реквиз" in low:
        return "requisites"
    if re.search(r"\bстр\b", low) or "страниц" in low:
        return "page"
    if "кол" in low or "объем" in low or "объём" in low:
        return "qty"
    if "цен" in low or "тариф" in low:
        return "price"
    if "стоим" in low or "сумм" in low:
        return "amount"
    if "изм" in low or re.search(r"\bед\b", low):
        return "unit"
    return ""


def _row_id(cells: list[str]) -> str:
    for cell in cells:
        if not cell:
            continue
        if ITEM_ID.fullmatch(cell) and cell != "0":
            return cell
        return ""
    return ""


def _looks_like_data(cells: list[str]) -> bool:
    return any(MONEY_CELL.search(cell) for cell in cells)


def _is_index_row(cells: list[str]) -> bool:
    bare = [cell for cell in cells if BARE_INT.fullmatch(cell)]
    money = [cell for cell in cells if MONEY_CELL.search(cell)]
    return len(bare) >= 4 and not money


def _is_total(cells: list[str]) -> bool:
    head = " ".join(cells[:2]).lower()
    return "итого" in head or "всего" in head


def _cell(value) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _cell_value(cell: str, role: str) -> float | None:
    if not role or cell in {"-", "—", "–"}:
        return None
    if role.endswith("qty") or role == "page":
        match = re.search(r"\d+(?:[.,]\d+)?", cell.replace(" ", "").replace("\u00a0", ""))
        if not match:
            return None
        value = money(match.group(0))
        return value
    if role.endswith(("amount", "price")) or role in {"amount", "price"}:
        match = MONEY_CELL.search(cell)
        if not match:
            return None
        return money(match.group(0))
    return None


def _loose_number(text: str) -> float | None:
    if MONEY_CELL.fullmatch(text) or BARE_INT.fullmatch(text):
        return money(text)
    return None


def _box(table, row: int, column: int) -> tuple[float, float]:
    try:
        cell = table.rows[row].cells[column]
    except Exception:
        return 0.0, 0.0
    if not cell:
        return 0.0, 0.0
    return float(cell[0]), float(cell[1])
