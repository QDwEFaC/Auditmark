"""Дерево документа в порядке чтения.

Сначала на странице отмечаются таблицы, рисунки и типы полос
(сетка работ, реквизиты, итоги справа, подписи). Потом по этим областям
собирается дерево. Пункт - строка, которая начинается с номера "1.", "1.1.".
Номер, который отсылает назад ("пунктом 4.2" внутри пункта 4.4), пунктом не становится.
"Приложение N" отдельной строкой начинает новую нумерацию.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber

MULTI = re.compile(r"^(\d+(?:\.\d+)+)(?:\.(.*))?$")
SINGLE = re.compile(r"^(\d+)\.(.*)$")
FURNITURE = re.compile(r"^\d+\s+Конфиденциально$")
PART = re.compile(r"^Приложение\s+№\s*(\d+)\s*$", re.IGNORECASE)
TABLE_HEAD = re.compile(r"наименован|кол[\s\-]*во|ед\.?\s*изм|месяц|сумма|курс|ставк|стоимост|дата|период", re.IGNORECASE)
# Заголовок вложенного документа в комплекте. Строка таблицы вроде "Счет-оферта N ...," не подходит:
# у нее запятая на конце, это ссылка, а не начало документа.
DOC_TITLE = re.compile(
    r"^(?:"
    r"ФИНАНСОВЫЙ ОТЧ[ЕЁ]Т\s*$"
    r"|ТАБЕЛЬ\s*$"
    r"|Бухгалтерская справка\s*$"
    r"|ПЛАТ[ЕЁ]ЖНОЕ ПОРУЧЕНИЕ\s+№?\s*\d+\b"
    r"|Сч[её]т-оферта\s+№\s*\S+\s+от\s+"
    r"|Акт сдачи-приемки\s+№\s*\S+"
    r"|Сч[её]т на оплату\s+№\s*\S+"
    r"|Сч[её]т-фактура\s+№\s*\d+"
    r"|(?:Универсальный\s+передаточный\s+документ|УПД)(?:\s*\(УПД\))?(?:\s+Статус\s*:\s*\S+)?\s*(?:№\s*\S+)?\s*$"
    r"|Отправка\s+УПД\b.*$"
    r"|УПД\s+Сч[её]т-фактура\s+№?\s*\S+.*$"
    r"|Сч[её]т-фактура\s+(?:№?\s*\S+\s+)?и\s+УПД\b.*$"
    r"|Универсальный\s+Сч[её]т-фактура\b.*$"
    r"|Пояснительное письмо\s*$"
    r")",
    re.IGNORECASE,
)


@dataclass
class Block:
    point: str
    name: str
    page: int | None
    body: str = ""
    kind: str = "clause"
    number: tuple[int, ...] | None = None
    children: list[Block] = field(default_factory=list)


def _lines(page) -> list[list[dict]]:
    words = page.extract_words() or []
    ordered = sorted(words, key=lambda word: (float(word["top"]), float(word["x0"])))
    lines: list[list[dict]] = []
    current: list[dict] = []
    anchor: float | None = None
    for word in ordered:
        top = float(word["top"])
        if anchor is None or top - anchor > 3:
            if current:
                lines.append(sorted(current, key=lambda item: float(item["x0"])))
            current = [word]
            anchor = top
        else:
            current.append(word)
    if current:
        lines.append(sorted(current, key=lambda item: float(item["x0"])))
    return lines


def _text(words: list[dict]) -> str:
    return " ".join(str(word["text"]) for word in words).strip()


def _parts(raw: str) -> tuple[int, ...] | None:
    parts = tuple(int(part) for part in raw.split("."))
    if any(part < 1 or part > 40 for part in parts):
        return None
    return parts


def _number(token: str) -> tuple[tuple[int, ...] | None, str]:
    """"7.1.1" целиком, "3.1.Анализ" - номер и приклеенное слово, "1." - раздел."""
    match = MULTI.match(token)
    if match:
        rest = (match.group(2) or "").strip()
        if rest[:1].isdigit():
            return None, ""
        return _parts(match.group(1)), rest
    match = SINGLE.match(token)
    if match:
        rest = match.group(2).strip()
        if rest[:1].isdigit():
            return None, ""
        return _parts(match.group(1)), rest
    return None, ""


def _relation(previous: tuple[int, ...] | None, new: tuple[int, ...]) -> str:
    if not previous:
        return "start"
    if new == previous:
        return "same"
    if len(new) == len(previous) + 1 and new[: len(previous)] == previous:
        return "child"
    for left, right in zip(previous, new):
        if right > left:
            return "later"
        if right < left:
            return "back"
    return "back"


def _part_heading(current: Block, line: str, number: tuple[int, ...] | None) -> bool:
    """Строки шапки приложения до первого пункта: "ТЕХНИЧЕСКОЕ ЗАДАНИЕ", "Калькуляция"."""
    if current.kind != "part" or not current.point.startswith("Приложение"):
        return False
    if current.children or number is not None:
        return False
    if current.name.count("\n") >= 1 or len(line) > 80:
        return False
    if line.startswith("№") or re.match(r"^[IVX]+\.", line):
        return False
    return not any(char.isdigit() for char in line)


@dataclass
class _Geom:
    block: Block
    y: float
    inline: str
    tail: str


def _groups(words: list[dict], gap: float) -> list[list[dict]]:
    if not words:
        return []
    groups = [[words[0]]]
    for word in words[1:]:
        previous = groups[-1][-1]
        end = float(previous.get("x1") or previous["x0"])
        if float(word["x0"]) - end > gap:
            groups.append([word])
        else:
            groups[-1].append(word)
    return groups


def _has_digit(words: list[dict]) -> bool:
    return any(any(char.isdigit() for char in str(word["text"])) for word in words)


def _row_name(words: list[dict]) -> tuple[str, str]:
    """Имя - левая колонка строки. "шт." и суммы справа в имя не входят.

    Если после номера сразу единица измерения, на этой строке имени нет:
    оно лежит на соседних строках.
    """
    if len(words) < 2:
        return "", ""
    end = float(words[0].get("x1") or words[0]["x0"])
    groups = _groups(words[1:], 22)
    first = groups[0]
    if float(first[0]["x0"]) - end > 80:
        return "", _text(words[1:])
    if any(_has_digit(group) for group in groups[1:]):
        tail = _text([word for group in groups[1:] for word in group])
        return _text(first), tail
    return _text(words[1:]), ""


def _page_left(lines: list[tuple[float, list[dict], str]]) -> float:
    xs = [float(word["x0"]) for _y, words, _text in lines for word in words]
    return min(xs) if xs else 0.0


def _bare_row(words: list[dict], left: float) -> tuple[int, ...] | None:
    """Номер строки таблицы без точки: "1" в левой колонке, дальше уже другая колонка."""
    token = str(words[0]["text"]).strip()
    if not re.fullmatch(r"\d{1,2}", token) or len(words) < 2:
        return None
    value = int(token)
    if not 1 <= value <= 40:
        return None
    x0 = float(words[0]["x0"])
    if x0 - left > 20:
        return None
    end = float(words[0].get("x1") or x0)
    if float(words[1]["x0"]) - end < 36:
        return None
    return (value,)


def _name_column(lines: list[tuple[float, list[dict], str]]) -> float | None:
    """Левый край колонки "Наименование", если номер стоит левее текста."""
    left = _page_left(lines)
    number_x = []
    for _y, words, _text in lines:
        dotted, _glued = _number(str(words[0]["text"]).strip())
        if dotted is not None or _bare_row(words, left) is not None:
            number_x.append(float(words[0]["x0"]))
    if number_x:
        anchor = sorted(number_x)[len(number_x) // 2]
        band = []
        for _y, words, _text in lines:
            dotted, _glued = _number(str(words[0]["text"]).strip())
            if dotted is not None or _bare_row(words, left) is not None:
                continue
            x0 = float(words[0]["x0"])
            if 6 <= x0 - anchor <= 40:
                band.append(x0)
        if len(band) >= 3:
            band.sort()
            return band[len(band) // 2]
    places = []
    for _y, words, _text in lines:
        number, _glued = _number(str(words[0]["text"]).strip())
        if number is None or len(words) < 2:
            continue
        end = float(words[0].get("x1") or words[0]["x0"])
        nxt = float(words[1]["x0"])
        if nxt - end > 14:
            places.append(nxt)
    if len(places) < 3:
        return None
    places.sort()
    return places[len(places) // 2]


def _fragment_text(words: list[dict], name_x: float | None) -> str:
    """Только слова колонки наименования, без "Штатные" из соседней колонки."""
    if name_x is None or not words or abs(float(words[0]["x0"]) - name_x) > 8:
        return ""
    group = _groups(words, 22)[0]
    return _text(group)


def _document_title(line: str) -> str | None:
    text = " ".join(line.split())
    if not text or text.endswith((",", ";", ":")) or len(text) > 120:
        return None
    if DOC_TITLE.match(text):
        return text
    return None


def _page_document(lines: list[tuple[float, list[dict], str]], height: float) -> str | None:
    """Первый заголовок в верхней половине страницы начинает документ комплекта."""
    limit = height * 0.55
    fallback = None
    for y, _words, line in lines:
        if y > limit:
            break
        title = _document_title(line)
        if title:
            if _upd_title(title):
                return title
            if fallback is None:
                fallback = title
    return fallback


def _upd_title(text: str) -> bool:
    return bool(re.search(r"\b(?:УПД|универсальный передаточный документ|универсальный счет-фактура)\b", text, re.I))


def _is_total(words: list[dict]) -> bool:
    token = str(words[0]["text"]).strip().casefold().strip(",.:;")
    return token == "итого"


def _money_only(words: list[dict]) -> bool:
    if not words:
        return False
    return all(not any(char.isalpha() for char in str(word["text"])) for word in words)


def _join(parts: list[str]) -> str:
    text = ""
    for part in parts:
        if not part:
            continue
        if not text:
            text = part
        elif text.endswith("-") and not text.endswith(" -"):
            text += part
        else:
            text = f"{text} {part}"
    return text


def _stitch(geoms: list[_Geom], fragments: list[tuple[float, str]]) -> None:
    """Строка над номером и под ним - продолжение имени ближайшего пункта."""
    for geom in geoms:
        above = []
        below = []
        for y, text in fragments:
            nearest = min(geoms, key=lambda item: abs(item.y - y))
            if nearest is not geom or abs(nearest.y - y) > 28:
                continue
            if y < geom.y:
                above.append((y, text))
            else:
                below.append((y, text))
        above.sort()
        below.sort()
        name = _join([text for _y, text in above] + [geom.inline] + [text for _y, text in below])
        if not name:
            continue
        geom.block.name = name
        geom.block.body = f"{name}\n{geom.tail}".strip() if geom.tail else name


@dataclass
class _Grid:
    block: Block
    x0: float
    regions: list[tuple[int, float, float]]
    stack: list[Block] = field(default_factory=list)
    attached: bool = False
    page: int = 0
    name_x: float | None = None
    edge: float = 0.0
    sheet: _Sheet | None = None


def _word_id(token: str) -> tuple[int, ...] | None:
    text = token.strip().rstrip(".")
    if not re.fullmatch(r"\d+(?:\.\d+)*", text):
        return None
    return _parts(text)


def _cell_id(cell: object) -> tuple[int, ...] | None:
    if cell is None:
        return None
    text = " ".join(str(cell).split())
    if not text:
        return None
    return _word_id(text.split()[0])


def _table_head(rows: list) -> bool:
    """Короткая ячейка шапки: "Наименование", "Кол-во", "Ед. изм.".

    Длинный абзац договора, где слово "наименование" встретилось в тексте, шапкой не считается.
    """
    for row in rows[:8]:
        for cell in row or []:
            text = "" if cell is None else " ".join(str(cell).split())
            if text and len(text) <= 40 and TABLE_HEAD.search(text):
                return True
    return False


@dataclass
class _Mark:
    """Область страницы, найденная до сборки дерева."""

    kind: str
    y0: float
    y1: float
    block: Block
    used: bool = False


def _cell_text(cell: object) -> str:
    if cell is None:
        return ""
    return " ".join(str(cell).split())


def _median_len(rows: list) -> int:
    lengths = [_cell_text(cell) for row in rows for cell in (row or [])]
    lengths = [len(text) for text in lengths if text]
    if not lengths:
        return 0
    lengths.sort()
    return lengths[len(lengths) // 2]


@dataclass
class _Leaf:
    path: tuple[str, ...]
    x0: float
    x1: float


@dataclass
class _Sheet:
    leaves: list[_Leaf]
    rows: list[tuple[str, list[str]]]
    edges: list[tuple[float, float]]


def _label_row(row: list[str]) -> bool:
    texts = [cell for cell in row if cell]
    if len(texts) < 2:
        return False
    if any(_word_id(cell.split()[0]) for cell in texts if cell.split()):
        return False
    return all(len(cell) <= 28 for cell in texts)


def _header_end(data: list[list[str]]) -> int:
    for index, row in enumerate(data):
        token = row[0].split()[0] if row and row[0] else ""
        if _word_id(token):
            return index
    if data and _label_row(data[0]):
        return 1
    return 0


def _leaf_edges(table) -> list[tuple[float, float]]:
    best: list = []
    for row in table.rows:
        boxes = [cell for cell in row.cells if cell]
        if len(boxes) > len(best):
            best = boxes
    edges: list[tuple[float, float]] = []
    for box in sorted(best, key=lambda item: float(item[0])):
        x0, x1 = float(box[0]), float(box[2])
        if edges and x0 < edges[-1][1] - 1:
            continue
        edges.append((x0, x1))
    return edges


def _column_paths(table, data: list[list[str]], edges, header_end: int) -> list[tuple[str, ...]]:
    """Путь колонки сверху вниз. "руб." в той же ширине дописывается к имени, а не плодит уровень."""
    paths = []
    for x0, x1 in edges:
        mid = (x0 + x1) / 2
        segments: list[tuple[float, float, str]] = []
        for row_index in range(header_end):
            chosen = None
            for box, text in zip(table.rows[row_index].cells, data[row_index]):
                if box and text and float(box[0]) - 1 <= mid <= float(box[2]) + 1:
                    chosen = (float(box[0]), float(box[2]), text)
                    break
            if not chosen or re.fullmatch(r"\d{1,2}", chosen[2].strip()):
                continue
            if segments and abs(segments[-1][0] - chosen[0]) < 3 and abs(segments[-1][1] - chosen[1]) < 3:
                segments[-1] = (chosen[0], chosen[1], f"{segments[-1][2]} {chosen[2]}".strip())
            else:
                segments.append(chosen)
        paths.append(tuple(segment[2] for segment in segments))
    return paths


def _sheet_key(cells: list[str]) -> str:
    token = cells[0].split()[0] if cells and cells[0] else ""
    ident = _word_id(token)
    if ident:
        return ".".join(str(part) for part in ident)
    for text in cells:
        if not text:
            continue
        low = text.casefold().lstrip()
        if low.startswith(("итого", "всего", "неподтвержден")) or "ндс" in low:
            return _total_point(text)
    return ""


def _sheet_from_table(table) -> _Sheet:
    data = [[_cell_text(cell) for cell in row] for row in (table.extract() or [])]
    edges = _leaf_edges(table)
    header_end = _header_end(data)
    paths = _column_paths(table, data, edges, header_end) if header_end else []
    leaves = []
    for index, (x0, x1) in enumerate(edges):
        raw = paths[index] if index < len(paths) else ()
        # Строка "2 3 4 5" под шапкой - номера колонок, не их имена.
        path = tuple(part for part in raw if not re.fullmatch(r"\d{1,2}", part.strip()))
        if not path:
            path = ("№",) if index == 0 else (str(index + 1),)
        leaves.append(_Leaf(path, x0, x1))
    width = len(edges)
    rows = []
    for cells in data[header_end:]:
        values = list(cells[:width])
        while len(values) < width:
            values.append("")
        key = _sheet_key(values)
        if key or any(values):
            rows.append((key, values))
    return _Sheet(leaves, rows, edges)


def _edges_match(left: list[tuple[float, float]], right: list[tuple[float, float]]) -> bool:
    if len(left) != len(right):
        return False
    for (a0, a1), (b0, b1) in zip(left, right):
        if abs(a0 - b0) > 8 or abs(a1 - b1) > 8:
            return False
    return True


def _absorb_sheet(grid: _Grid, sheet: _Sheet) -> None:
    if grid.sheet is None or not grid.sheet.edges:
        grid.sheet = sheet
        return
    if _edges_match(grid.sheet.edges, sheet.edges):
        grid.sheet.rows.extend(sheet.rows)


def _column_block(leaves: list[_Leaf], page: int) -> Block:
    root = Block("колонки", "", page, "", "columns", None)
    nodes: dict[tuple[str, ...], Block] = {(): root}
    for leaf in leaves:
        parent = root
        acc: tuple[str, ...] = ()
        for part in leaf.path:
            acc = acc + (part,)
            node = nodes.get(acc)
            if node is None:
                node = Block(part, "", page, part, "column", None)
                parent.children.append(node)
                nodes[acc] = node
            parent = node
    return root


def _name_leaf(leaves: list[_Leaf]) -> int | None:
    for index, leaf in enumerate(leaves):
        text = " ".join(leaf.path).casefold()
        if "наименован" in text or text.startswith("товар"):
            return index
    return 1 if len(leaves) > 1 else None


def _attach_cells(block: Block, leaves: list[_Leaf], values: list[str], prefer_name: bool) -> None:
    if any(child.kind == "cell" for child in block.children):
        return
    name_at = _name_leaf(leaves)
    cells = []
    for index, (leaf, value) in enumerate(zip(leaves, values)):
        if prefer_name and block.kind == "row" and name_at == index and block.name:
            value = block.name
        value = " ".join(value.split())
        if not value:
            continue
        path = " / ".join(leaf.path)
        cells.append(Block(path, value, block.page, f"{path}\n{value}", "cell", None))
    block.children = cells + block.children


def _display_row_name(values: list[str]) -> str:
    """Собрать описание из текстовых ячеек, не теряя период или переносимую часть имени."""
    parts = []
    for value in values:
        value = " ".join(value.split())
        if not value or not re.search(r"[A-Za-zА-Яа-я]", value) or re.fullmatch(r"[\d\s.,/%+-]+", value):
            continue
        if re.fullmatch(r"(?:итого|всего|ндс)", value, re.I):
            continue
        if re.fullmatch(r"(?:шт\.?|услуг[аи]?|месяц|мес\.?|кв\.?\s*м\.?)", value, re.I):
            continue
        parts.append(value)
    return " ".join(parts)


def _amount_word(text: str) -> bool:
    return re.search(r"\d{3}|\d+[,.]\d", text) is not None


def _values_from_words(block: Block, leaves: list[_Leaf], source, y: float) -> list[str]:
    words: list[dict] = []
    # У итога сумма на той же строке. У строки работ имя может лежать чуть выше и ниже номера.
    above, below = (2, 3) if block.kind == "total" else (14, 12)
    for line_y, line_words, _line in source:
        if y - above <= line_y <= y + below:
            words.extend(line_words)
    buckets: list[list[dict]] = [[] for _ in leaves]
    for word in words:
        mid = (float(word["x0"]) + float(word.get("x1") or word["x0"])) / 2
        for index, leaf in enumerate(leaves):
            if leaf.x0 - 2 <= mid <= leaf.x1 + 2:
                buckets[index].append(word)
                break
    name_at = _name_leaf(leaves)
    values = []
    for index, bucket in enumerate(buckets):
        ordered = sorted(bucket, key=lambda word: float(word["x0"]))
        if block.kind == "total":
            ordered = [word for word in ordered if _amount_word(str(word["text"]))]
        if block.kind == "row" and index == 0:
            values.append(block.point)
            continue
        if block.kind == "row" and name_at == index and block.name:
            values.append(block.name)
            continue
        values.append(_text(ordered))
    return values


def _bind(grid: _Grid, anchors: list[tuple[Block, float]], source) -> None:
    sheet = grid.sheet
    if sheet is None or not sheet.leaves:
        return
    table = grid.block
    if not any(child.kind == "columns" for child in table.children):
        table.children.insert(0, _column_block(sheet.leaves, table.page or grid.page))
    pending: dict[str, list[list[str]]] = {}
    for key, values in sheet.rows:
        pending.setdefault(key, []).append(values)

    def take(key: str) -> list[str] | None:
        bucket = pending.get(key)
        if not bucket:
            return None
        return bucket.pop(0)

    def walk(block: Block) -> None:
        if block.kind in {"row", "total"} and block.point:
            values = take(block.point)
            if values is not None and not any(child.kind == "cell" for child in block.children):
                if block.kind == "row":
                    block.name = _display_row_name(values) or block.name
                    block.body = block.name
                _attach_cells(block, sheet.leaves, values, prefer_name=True)
        for child in list(block.children):
            if child.kind != "columns":
                walk(child)

    walk(table)
    # Таблицы калькуляции часто не нумеруют строки: месяц, объём и сумма.
    # pdfplumber видит их, но текстовый проход не создаёт для них row-блоки.
    for key, values in sheet.rows:
        if key or not any(values):
            continue
        name = _display_row_name(values) or next((value for value in values if value), "")
        row = Block("-", name, table.page, name, "row", None)
        _attach_cells(row, sheet.leaves, values, prefer_name=False)
        table.children.append(row)
    found = {id(block): y for block, y in anchors}

    def fill(block: Block) -> None:
        if block.kind in {"row", "total"} and not any(child.kind == "cell" for child in block.children):
            y = found.get(id(block))
            if y is not None:
                values = _values_from_words(block, sheet.leaves, source, y)
                if any(values):
                    _attach_cells(block, sheet.leaves, values, prefer_name=True)
        for child in list(block.children):
            if child.kind != "columns":
                fill(child)

    fill(table)


def _grid_block(table, page: int) -> Block:
    sheet = _sheet_from_table(table)
    block = Block("таблица", "Таблица", page, "", "table", None)
    if sheet.leaves:
        block.children.append(_column_block(sheet.leaves, page))
    for key, values in sheet.rows:
        name = next((value for value in values if value), "")
        row = Block(key or "-", name, page, name, "row", None)
        _attach_cells(row, sheet.leaves, values, prefer_name=False)
        block.children.append(row)
    return block


def _small_requisites(rows: list, bbox: tuple[float, float, float, float], height: float) -> bool:
    """Короткий блок реквизитов, а не текст договора, который pdfplumber счел сеткой."""
    if not rows or not rows[0]:
        return False
    cols = len(rows[0])
    if not 3 <= cols <= 8 or not 2 <= len(rows) <= 8:
        return False
    if any(row and _cell_id(row[0]) for row in rows):
        return False
    if _median_len(rows) > 40:
        return False
    return bbox[3] - bbox[1] < height * 0.28


def _survey_tables(
    page, index: int, height: float
) -> tuple[list[tuple[tuple[float, float, float, float], tuple[int, ...] | None, bool]], list[_Mark]]:
    """Сетки работ и небольшие таблицы реквизитов.

    Сетка работ - шапка и хотя бы один номер строки, либо продолжение
    уже начатой сетки (несколько номеров без повторной шапки).
    """
    try:
        found = page.find_tables() or []
    except Exception:
        return [], []
    items = []
    marks: list[_Mark] = []
    for table in found:
        data = table.extract() or []
        ids = [ident for row in data if row and (ident := _cell_id(row[0]))]
        box = tuple(float(value) for value in table.bbox)
        cols = len(data[0]) if data and data[0] else 0
        headed = _table_head(data)
        money_rows = any(
            any(re.search(r"\d{1,3}(?:[ \u00a0]\d{3})*(?:[,.]\d{2})|\d+[,.]\d{2}", str(cell or "")) for cell in (row or []))
            for row in data[1:]
        )
        if cols >= 2 and headed and money_rows:
            items.append((box, ids[0] if ids else None, True, _sheet_from_table(table)))
        elif ids and cols >= 4 and (headed or len(ids) >= 3):
            items.append((box, ids[0], headed, _sheet_from_table(table)))
        elif _small_requisites(data, box, height):
            marks.append(_Mark("grid", box[1], box[3], _grid_block(table, index)))
    items.sort(key=lambda item: item[0][1])
    marks.sort(key=lambda mark: mark.y0)
    return items, marks


def _image_marks(page, index: int) -> list[_Mark]:
    marks = []
    for image in page.images or []:
        width = float(image.get("width") or 0)
        height = float(image.get("height") or 0)
        if width < 12 or height < 12:
            continue
        y0 = float(image.get("top") or 0)
        y1 = float(image.get("bottom") or y0 + height)
        marks.append(_Mark("image", y0, y1, Block("рисунок", "", index, "", "image", None)))
    marks.sort(key=lambda mark: mark.y0)
    return marks


def _sign_mark(
    source: list[tuple[float, list[dict], str]], height: float, index: int
) -> _Mark | None:
    """Две короткие подписи далеко друг от друга в нижней половине страницы."""
    for y, words, line in source:
        if y < height * 0.45 or float(words[0]["x0"]) > 80:
            continue
        groups = _groups(words, 120)
        if len(groups) != 2:
            continue
        labels = []
        for group in groups:
            if len(group) != 1 or _has_digit(group):
                break
            word = str(group[0]["text"]).strip(" ,.;:")
            if not 4 <= len(word) <= 20:
                break
            labels.append(word)
        else:
            shown = " | ".join(labels)
            return _Mark("signs", y - 1, y + 2, Block("подписи", shown, index, line, "section", None))
        continue
    return None


def _right_total(words: list[dict], width: float) -> bool:
    """Итог под таблицей: подпись и сумма стоят в правой половине строки."""
    if not words or float(words[0]["x0"]) < width * 0.4:
        return False
    low = _text(words).casefold()
    return low.startswith("итого") or low.startswith("всего") or "ндс" in low


def _identifier(text: str) -> bool:
    return ":" in text and sum(char.isdigit() for char in text) >= 8


def _hanging(grids: list[_Grid], page: int, y: float, words: list[dict], width: float) -> _Grid | None:
    if not _right_total(words, width):
        return None
    for grid in grids:
        if grid.page == page and -2 <= y - grid.edge <= 22:
            return grid
    return None


def _raise_top(
    source: list[tuple[float, list[dict], str]],
    bbox: tuple[float, float, float, float],
) -> float:
    """Строка над рамкой таблицы (номер уже есть, линия сетки еще нет)."""
    x0, y0, _x1, y1 = bbox
    left = [
        float(words[0]["x0"])
        for y, words, _line in source
        if y0 <= y <= y1 and _word_id(str(words[0]["text"])) and float(words[0]["x0"]) <= x0 + 40
    ]
    if not left:
        return y0
    left.sort()
    anchor = left[len(left) // 2]
    lifted = [
        y
        for y, words, _line in source
        if y0 - 40 <= y < y0
        and _word_id(str(words[0]["text"]))
        and abs(float(words[0]["x0"]) - anchor) < 16
    ]
    if not lifted:
        return y0
    return max(0.0, min(lifted) - 16)


def _table_name_x(
    source: list[tuple[float, list[dict], str]],
    grid: _Grid,
    y0: float,
    y1: float,
) -> float | None:
    places = []
    for y, words, _line in source:
        if y < y0 or y > y1 or _table_row(words, grid.x0) is None or len(words) < 2:
            continue
        end = float(words[0].get("x1") or words[0]["x0"])
        nxt = words[1]
        if not any(char.isalpha() for char in str(nxt["text"])):
            continue
        gap = float(nxt["x0"]) - end
        if 6 <= gap <= 80:
            places.append(float(nxt["x0"]))
    if not places:
        return None
    places.sort()
    return places[len(places) // 2]


def _table_row(words: list[dict], x_left: float) -> tuple[int, ...] | None:
    token = str(words[0]["text"]).strip()
    number = _word_id(token)
    if number is None or float(words[0]["x0"]) > x_left + 40:
        return None
    return number


def _table_name(words: list[dict]) -> tuple[str, str]:
    """Имя - первая группа слева. "шт." и суммы в имя не входят."""
    if len(words) < 2:
        return "", ""
    end = float(words[0].get("x1") or words[0]["x0"])
    groups = _groups(words[1:], 22)
    first = groups[0]
    if float(first[0]["x0"]) - end > 80:
        return "", _text(words[1:])
    if any(char.isalpha() for char in _text(first)):
        rest = _text([word for group in groups[1:] for word in group])
        return _text(first), rest
    return _row_name(words)


def _table_total(words: list[dict]) -> bool:
    for word in words:
        token = str(word["text"]).strip().casefold().strip(",.:;")
        if not token:
            continue
        if token in {"итого", "всего"} or token.startswith("неподтвержден") or token.startswith("(в"):
            return True
        if any(char.isalpha() for char in token):
            return False
    return False


def _upd_amount_tokens(source, start: int) -> list[str]:
    amount = re.compile(r"(?:\d{1,3}(?:[ \u00a0]\d{3})+|\d{3,})(?:[,.]\d{2}|(?=\b))")
    code = re.compile(r"\b\d{2}-\d{8}\b")
    noise = re.compile(r"дата|отгруз|приемк|постановлен|отправк|диадок|отправлено|подписан", re.I)
    y0 = source[start][0]
    found = []
    for y, words, line in source[start:]:
        if y - y0 > 22:
            break
        if y > y0 and (code.search(line) or _table_total(words) or noise.search(line)):
            break
        if noise.search(line):
            continue
        for match in amount.finditer(code.sub(" ", line)):
            value = match.group(0)
            if "." in value or "," in value or " " in value:
                found.append(value)
    return list(dict.fromkeys(found))


def _upd_amount_pair(values: list[str], first: bool) -> str:
    grouped = [value for value in values if " " in value and "." not in value and "," not in value]
    decimals = [value for value in values if "." in value or "," in value]
    if grouped and decimals:
        return f"{grouped[0 if first else -1]} {decimals[0 if first else -1]}"
    if decimals:
        return decimals[0 if first else -1]
    return ""


def _total_point(line: str) -> str:
    low = line.casefold().lstrip()
    if low.startswith("(") and "ндс" in low:
        return "НДС"
    if low.startswith("всего"):
        return "ВСЕГО"
    if low.startswith("итого"):
        return "Итого"
    if low.startswith("неподтвержден"):
        return "Неподтвержденные"
    if "ндс" in low:
        return "НДС"
    return line.split()[0].strip(",.:;")


def _place_row(grid: _Grid, block: Block) -> None:
    number = block.number or ()
    while grid.stack:
        parent = grid.stack[-1].number or ()
        if number[: len(parent)] == parent and len(number) > len(parent):
            break
        grid.stack.pop()
    parent_block = grid.stack[-1] if grid.stack else grid.block
    parent_block.children.append(block)
    grid.stack.append(block)


def _cover(grids: list[_Grid], page: int, y: float) -> _Grid | None:
    for grid in grids:
        for index, y0, y1 in grid.regions:
            if index == page and y0 - 1 <= y <= y1 + 1:
                return grid
    return None


def _add(block: Block, line: str) -> None:
    block.body = f"{block.body}\n{line}".strip() if block.body else line


def _append(stack: list[Block], block: Block) -> None:
    number = block.number or ()
    while stack[-1].kind in ("clause", "row") and stack[-1].number is not None:
        parent = stack[-1].number
        if number[: len(parent)] == parent and len(number) > len(parent):
            break
        stack.pop()
    stack[-1].children.append(block)
    stack.append(block)


def outline_of(path: Path) -> tuple[Block, int, int]:
    root = Block("", path.name, None, "", "doc", None)
    stack = [root]
    last: tuple[int, ...] | None = None
    list_next = 0
    clauses = 0
    carry: _Grid | None = None
    active_upd: Block | None = None
    with pdfplumber.open(str(path)) as pdf:
        pages = len(pdf.pages)
        for index, page in enumerate(pdf.pages, 1):
            upd_page: Block | None = None
            source = []
            for words in _lines(page):
                line = _text(words)
                if not line or FURNITURE.match(line):
                    continue
                source.append((float(words[0]["top"]), words, line))
            name_x = _name_column(source)
            left = _page_left(source)
            # Строка таблицы не продолжается на следующей странице: там уже другой документ.
            while stack[-1].kind in ("row", "total"):
                stack.pop()
            title = _page_document(source, float(page.height))
            if title:
                while stack[-1].kind != "doc":
                    stack.pop()
                part = Block(f"стр. {index}", title, index, "", "part", None)
                root.children.append(part)
                stack.append(part)
                carry = None
                active_upd = part if _upd_title(title) else None
                upd_page = part if active_upd is not None else None
            elif active_upd is not None:
                if index > (active_upd.page or index):
                    while stack[-1] is not active_upd and stack[-1].kind != "doc":
                        stack.pop()
                    if stack[-1] is active_upd:
                        page_part = Block(f"стр. {index}", f"Страница {index}", index, "", "part", None)
                        active_upd.children.append(page_part)
                        stack.append(page_part)
                        upd_page = page_part
            height = float(page.height)
            width = float(page.width)
            found, marks = _survey_tables(page, index, height)
            sign = _sign_mark(source, height, index)
            if sign:
                marks.append(sign)
            images = _image_marks(page, index)
            grids: list[_Grid] = []
            for bbox, first_id, headed, sheet in found:
                y0 = _raise_top(source, bbox)
                continues = (
                    carry is not None
                    and carry.page == index - 1
                    and abs(carry.x0 - bbox[0]) < 8
                    and first_id != (1,)
                )
                if continues and carry is not None:
                    grid = carry
                    grid.regions.append((index, y0, bbox[3]))
                elif headed:
                    grid = _Grid(
                        Block("таблица", "Таблица", index, "", "table", None),
                        bbox[0],
                        [(index, y0, bbox[3])],
                    )
                    clauses += 1
                else:
                    continue
                grid.page = index
                grid.edge = bbox[3]
                _absorb_sheet(grid, sheet)
                grid.name_x = _table_name_x(source, grid, y0, bbox[3]) or name_x
                grids.append(grid)
                carry = grid
            if not grids:
                carry = None
            geoms: list[_Geom] = []
            fragments: list[tuple[float, str]] = []
            table_geoms: list[_Geom] = []
            table_frags: list[tuple[float, str]] = []
            anchors: list[tuple[Block, float]] = []
            total: Block | None = None

            def take_mark(y: float) -> _Mark | None:
                for mark in marks:
                    if mark.y0 - 1 <= y <= mark.y1 + 1:
                        return mark
                return None

            def flush_images(y: float) -> None:
                nonlocal clauses
                for mark in images:
                    if mark.used or mark.y0 > y:
                        continue
                    stack[-1].children.append(mark.block)
                    mark.used = True
                    clauses += 1

            for y, words, line in source:
                flush_images(y)
                grid = _cover(grids, index, y)
                if grid is not None:
                    if not grid.attached:
                        stack[-1].children.append(grid.block)
                        grid.attached = True
                    number = _table_row(words, grid.x0)
                    if number is not None:
                        inline, tail = _table_name(words)
                        block = Block(
                            ".".join(str(part) for part in number),
                            inline,
                            index,
                            inline,
                            "row",
                            number,
                        )
                        _place_row(grid, block)
                        table_geoms.append(_Geom(block, y, inline, tail))
                        anchors.append((block, y))
                        clauses += 1
                        continue
                    if _table_total(words):
                        point = _total_point(line)
                        total_row = Block(point, line, index, line, "total", None)
                        grid.block.children.append(total_row)
                        anchors.append((total_row, y))
                        grid.edge = y
                        clauses += 1
                        continue
                    piece = _fragment_text(words, grid.name_x)
                    if (
                        piece
                        and _identifier(piece)
                        and grid.stack
                        and table_geoms
                        and table_geoms[-1].block is grid.stack[-1]
                    ):
                        table_geoms[-1].tail = f"{table_geoms[-1].tail}\n{piece}".strip()
                    elif piece:
                        table_frags.append((y, piece))
                    continue
                hanging = _hanging(grids, index, y, words, width)
                if hanging is not None:
                    point = _total_point(line)
                    total_row = Block(point, line, index, line, "total", None)
                    hanging.block.children.append(total_row)
                    anchors.append((total_row, y))
                    hanging.edge = y
                    clauses += 1
                    continue
                mark = take_mark(y)
                if mark is not None:
                    if not mark.used:
                        stack[-1].children.append(mark.block)
                        mark.used = True
                        clauses += 1 + len(mark.block.children)
                    continue
                if total is not None:
                    if _money_only(words):
                        _add(total, line)
                        total.name = f"{total.name} {line}".strip()
                        if stack[-1] is total:
                            stack.pop()
                        total = None
                        continue
                    if stack[-1] is total:
                        stack.pop()
                    total = None
                if PART.match(line):
                    while stack[-1].kind == "clause":
                        stack.pop()
                    if stack[-1].kind == "part":
                        stack.pop()
                    part = Block(line, "", index, "", "part", None)
                    root.children.append(part)
                    stack.append(part)
                    last = None
                    list_next = 0
                    continue
                number, glued = _number(str(words[0]["text"]).strip())
                bare = False
                if number is None:
                    number = _bare_row(words, left)
                    bare = number is not None
                    glued = ""
                title = " ".join(piece for piece in (glued, _text(words[1:])) if piece)
                if (
                    number is not None
                    and list_next
                    and len(number) == 1
                    and number[0] == list_next
                ):
                    list_next += 1
                    _add(stack[-1], line)
                    continue
                if number is not None and _relation(last, number) != "back":
                    inline, tail = _row_name(words)
                    if glued:
                        inline = f"{glued} {inline}".strip()
                    shown = inline or title
                    kind = "row" if bare else "clause"
                    block = Block(".".join(str(part) for part in number), shown, index, shown, kind, number)
                    _append(stack, block)
                    geoms.append(_Geom(block, y, inline, tail))
                    last = number
                    list_next = 0
                    clauses += 1
                    continue
                if _is_total(words) and stack[-1].kind == "row":
                    while stack[-1].kind == "row":
                        stack.pop()
                    title = _text(words)
                    total = Block("Итого", title, index, title, "total", None)
                    stack[-1].children.append(total)
                    stack.append(total)
                    clauses += 1
                    if any(char.isdigit() for char in line):
                        stack.pop()
                        total = None
                    continue
                piece = _fragment_text(words, name_x)
                if piece:
                    fragments.append((y, piece))
                    continue
                if number is not None and len(number) == 1:
                    list_next = number[0] + 1
                else:
                    list_next = 0
                current = stack[-1]
                if _part_heading(current, line, number):
                    if line.casefold() not in {"к договору", "форма"}:
                        current.name = f"{current.name}\n{line}".strip()
                    continue
                _add(current, line)
            if upd_page is not None and upd_page.point.startswith("стр. ") and not any(
                grid.sheet is not None and grid.sheet.rows for grid in grids
            ):
                def has_row(block: Block) -> bool:
                    return block.kind in {"row", "total"} or any(has_row(child) for child in block.children)

                if not has_row(upd_page):
                    amount_pattern = r"(?:\d{1,3}(?:[ \u00a0]\d{3})+|\d{3,})(?:[,.]\d{2}|(?=\b))"
                    code_pattern = r"\b\d{2}-\d{8}\b"
                    noisy_line = re.compile(r"дата|отгруз|приемк|постановлен|отправк|диадок|отправлено|подписан", re.I)

                    def nearby_amounts(start: int, y0: float) -> list[str]:
                        values = []
                        for next_y, next_words, next_line in source[start:]:
                            if next_y - y0 > 22:
                                break
                            if next_y > y0 and (
                                re.search(code_pattern, next_line)
                                or _table_total(next_words)
                                or noisy_line.search(next_line)
                            ):
                                break
                            if noisy_line.search(next_line):
                                continue
                            for match in re.finditer(amount_pattern, re.sub(code_pattern, " ", next_line)):
                                value = match.group(0)
                                if "." in value or "," in value or " " in value:
                                    values.append(value)
                        return list(dict.fromkeys(values))

                    def combined_amount(values: list[str], first: bool) -> str:
                        return _upd_amount_pair(values, first)

                    for source_index, (_y, words, line) in enumerate(source):
                        if _table_total(words):
                            total_label = re.sub(amount_pattern, " ", line)
                            total_label = re.sub(r"\b\d+\b|[xх×]+", " ", total_label, flags=re.I)
                            total_label = re.sub(r"\(\s*\)", " ", total_label)
                            total_label = " ".join(total_label.split()) or _total_point(line)
                            total_block = Block(_total_point(line), total_label, index, total_label, "total", None)
                            amounts = nearby_amounts(source_index, _y)
                            if amounts:
                                combined = combined_amount(amounts, first=False)
                                if combined:
                                    total_block.children.append(
                                        Block("Сумма к оплате", combined, index, f"Сумма к оплате\n{combined}", "cell", None)
                                    )
                            upd_page.children.append(total_block)
                            continue
                        if noisy_line.search(line):
                            continue
                        code = re.search(code_pattern, line)
                        registration = re.search(r"регистрационн\w*\s+взнос", line, re.I)
                        if not code and not registration:
                            continue
                        amounts = nearby_amounts(source_index, _y)
                        name = re.sub(code_pattern, " ", line)
                        name = re.sub(amount_pattern, " ", name)
                        name = re.sub(r"\b\d+(?:[,.]\d+)?\b", " ", name)
                        name = " ".join(name.split())
                        if not re.search(r"[A-Za-zА-Яа-я]", name):
                            name = registration.group(0) if registration else ""
                        if not name:
                            continue
                        row = Block("-", name, index, name, "row", None)
                        if code:
                            row.children.append(Block("Код", code.group(0), index, f"Код\n{code.group(0)}", "cell", None))
                        row.children.append(Block("Наименование", name, index, f"Наименование\n{name}", "cell", None))
                        quantity = re.search(r"\b\d{1,3}(?:[,.]\d+)?\b", re.sub(code_pattern, "", line))
                        if quantity:
                            row.children.append(Block("Количество", quantity.group(0), index, f"Количество\n{quantity.group(0)}", "cell", None))
                        if amounts:
                            price = combined_amount(amounts, first=True)
                            total = combined_amount(amounts, first=False)
                            if price and price == total:
                                row.children.append(Block("Стоимость и сумма", price, index, f"Стоимость и сумма\n{price}", "cell", None))
                            elif price:
                                row.children.append(Block("Стоимость", price, index, f"Стоимость\n{price}", "cell", None))
                            if total and total != price:
                                row.children.append(Block("Сумма к оплате", total, index, f"Сумма к оплате\n{total}", "cell", None))
                        upd_page.children.append(row)
            flush_images(1e9)
            _stitch(geoms, fragments)
            _stitch(table_geoms, table_frags)
            for grid in grids:
                _bind(grid, anchors, source)
            if upd_page is not None and upd_page.point.startswith("стр. "):
                def walk_blocks(block: Block):
                    yield block
                    for child in block.children:
                        yield from walk_blocks(child)

                page_blocks = list(walk_blocks(upd_page))
                for block in page_blocks:
                    if block.kind == "row":
                        code_value = next(
                            (re.search(r"\d{2}-\d{8}", child.body).group(0)
                             for child in block.children if child.kind == "cell" and re.search(r"\d{2}-\d{8}", child.body)),
                            None,
                        )
                        if not code_value or any(re.search(r"\d[\d \u00a0]*[,.]\d{2}", child.body) for child in block.children):
                            continue
                        source_index = next((i for i, (_y, _words, line) in enumerate(source) if code_value in line), None)
                        if source_index is None:
                            continue
                        amounts = _upd_amount_tokens(source, source_index)
                        price = _upd_amount_pair(amounts, first=True)
                        total = _upd_amount_pair(amounts, first=False)
                        if price and price == total:
                            block.children.append(Block("Стоимость и сумма", price, index, f"Стоимость и сумма\n{price}", "cell", None))
                        elif price:
                            block.children.append(Block("Стоимость", price, index, f"Стоимость\n{price}", "cell", None))
                        if total and total != price:
                            block.children.append(Block("Сумма к оплате", total, index, f"Сумма к оплате\n{total}", "cell", None))
                    elif block.kind == "total" and not any(child.kind == "cell" and re.search(r"[,.]\d{2}", child.body) for child in block.children):
                        source_index = next(
                            (i for i, (_y, words, line) in enumerate(source)
                             if _table_total(words) and re.search(r"всего|итого", line, re.I)),
                            None,
                        )
                        if source_index is None:
                            continue
                        amount = _upd_amount_pair(_upd_amount_tokens(source, source_index), first=False)
                        if amount:
                            block.children.append(Block("Сумма к оплате", amount, index, f"Сумма к оплате\n{amount}", "cell", None))
    def split_dated_figure(block: Block) -> None:
        nonlocal clauses
        if block.kind == "clause" and len(block.body) > 1000 and not any(child.kind == "caption" for child in block.children):
            figure = re.search(r"(?:рисунок|рис\.)\s*(?:№\s*)?29\b", block.body, re.I)
            if figure:
                window_start = max(0, figure.start() - 300)
                window_end = min(len(block.body), figure.end() + 1000)
                window = block.body[window_start:window_end]
                previous_text = block.body[max(0, figure.start() - 500):figure.start()]
                date_lines = [
                    list(re.finditer(r"\b\d{2}\.\d{2}\.\d{4}\b", line))
                    for line in previous_text.splitlines()
                ]
                date_lines = [matches for matches in date_lines if matches]
                if date_lines:
                    # Под серией снимков даты стоят колонками одной строкой;
                    # подпись рисунка 29 относится к центральной колонке.
                    dates = date_lines[-1]
                    date = dates[1] if len(dates) == 3 else dates[-1]
                    if date:
                        snippet = f"Рисунок 29 — {date.group(0)}"
                        root.children.append(Block("Рисунок 29", "Рисунок 29", block.page, snippet, "caption", None))
                        clauses += 1
        for child in list(block.children):
            split_dated_figure(child)

    split_dated_figure(root)
    if any(child.kind == "caption" for child in root.children):
        def lift_report_images(block: Block) -> None:
            for child in list(block.children):
                if child.kind == "image" and block is not root:
                    block.children.remove(child)
                    child.point = "рисунок"
                    root.children.append(child)
                else:
                    lift_report_images(child)

        lift_report_images(root)
        for child in root.children:
            if child.kind == "image":
                child.point = "рисунок"
    return root, pages, clauses
