"""Скрытое пространство вхождений.

Слово переходит в тройку (роль, тождество, значение).
Роль - кластер колонок по вектору верхнего мешка и гистограмме форм.
Тождество - вектор нечисловых слов строки.
Значение - число или день на отдельной оси.
Пара внутри комплекта есть только когда роль одна.
Близкие строки одного документа складываются, затем группы назначаются минимальной стоимостью.
Кобграница - модуль разности сумм. Ноль находкой не пишется.
Налог внутри суммы - отдельная величина, не второе свидетельство той же работы.
"""

from __future__ import annotations

import functools
import json
import math
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import pdfplumber

from experiments.morphism.gold import PACKAGES
from experiments.morphism.read import INPUT, OUT

ENCODER = "deepvk/USER2-base"
SYNTH = Path(__file__).resolve().parents[2].parent / "32-mec" / "input" / "synthetic"
TOKEN = re.compile(r"[0-9A-Za-zА-Яа-яЁё-]{2,}")
DECIMAL = re.compile(r"\d+[.,]\d{2}")
INTEGER = re.compile(r"^\d+$")


@dataclass
class Word:
    text: str
    x: float
    y: float
    shape: str
    kind: str
    value: float | None
    x1: float = 0.0


@dataclass
class Cell:
    text: str
    kind: str
    value: float
    y: float
    vat: bool = False


@dataclass
class Column:
    package: str
    document: str
    page: int
    header: str
    tokens: list[str] = field(default_factory=list)
    cells: dict[int, Cell] = field(default_factory=dict)
    signature: np.ndarray | None = None
    role: int = -1


@dataclass
class Row:
    package: str
    document: str
    page: int
    index: int
    identity: str
    values: dict[int, Cell] = field(default_factory=dict)
    vector: np.ndarray | None = None


def shape_of(text: str) -> str:
    marks = []
    for char in text:
        if char.isdigit():
            kind = "D"
        elif char.isalpha():
            kind = "L"
        elif char.isspace():
            kind = "S"
        else:
            kind = "P"
        if not marks or marks[-1] != kind:
            marks.append(kind)
    return "".join(marks) or "E"


def value_of(text: str) -> tuple[str, float | None]:
    raw = text.strip().strip(",;")
    dated = re.search(r"(\d{1,2})[./](\d{1,2})[./](\d{2,4})", raw)
    if dated and not re.search(r"\d{5,}", raw):
        day, month, year = (int(part) for part in dated.groups())
        if year < 100:
            year += 2000
        try:
            return "date", float(date(year, month, day).toordinal())
        except ValueError:
            return "word", None
    if DECIMAL.search(raw):
        number = _money(raw)
        if number is not None:
            return "decimal", number
    if INTEGER.fullmatch(raw):
        return "integer", float(raw)
    return "word", None


def _money(raw: str) -> float | None:
    token = DECIMAL.search(raw.replace("\u00a0", " "))
    if token is None:
        return None
    body = token.group(0).replace(" ", "").replace(",", ".")
    try:
        return round(float(body), 2)
    except ValueError:
        return None


def read_words(path: Path) -> list[tuple[int, list[Word]]]:
    pages = []
    with pdfplumber.open(str(path)) as pdf:
        for number, page in enumerate(pdf.pages, 1):
            words = []
            for item in page.extract_words() or []:
                text = str(item.get("text") or "").strip()
                if not text:
                    continue
                kind, value = value_of(text)
                x0 = float(item.get("x0") or 0)
                words.append(Word(
                    text, x0, float(item.get("top") or 0),
                    shape_of(text), kind, value, float(item.get("x1") or x0),
                ))
            if words:
                pages.append((number, words))
    return pages


def _cut(values: list[float]) -> float:
    unique = sorted(set(round(value, 1) for value in values))
    gaps = [right - left for left, right in zip(unique, unique[1:]) if right - left >= 1]
    if len(gaps) < 2:
        return 8.0
    best_score = -1.0
    best = float(np.median(gaps))
    ordered = sorted(gaps)
    for index in range(1, len(ordered)):
        left, right = ordered[:index], ordered[index:]
        score = float(np.mean(right) - np.mean(left))
        if score > best_score:
            best_score = score
            best = (float(np.mean(left)) + float(np.mean(right))) / 2
    return max(best, 4.0)


def _bands(places: list[float], cut: float) -> list[int]:
    order = sorted(range(len(places)), key=lambda index: places[index])
    band = [-1] * len(places)
    current = 0
    band[order[0]] = 0
    last = places[order[0]]
    for index in order[1:]:
        if places[index] - last > cut:
            current += 1
        band[index] = current
        last = places[index]
    return band


def _index_marks(words: list[Word]) -> set[int]:
    """Строка номеров колонок: несколько растущих маленьких целых на одной высоте."""
    marked: set[int] = set()
    ys = _bands([word.y for word in words], 3.0)
    groups: dict[int, list[int]] = defaultdict(list)
    for index, band in enumerate(ys):
        if words[index].kind == "integer" and words[index].value is not None and words[index].value <= 30:
            groups[band].append(index)
    for indexes in groups.values():
        if len(indexes) < 4:
            continue
        ordered = sorted(indexes, key=lambda index: words[index].x)
        values = [words[index].value for index in ordered]
        if values == sorted(values) and len(set(values)) == len(values):
            marked.update(ordered)
    return marked


def _glue(words: list[Word]) -> list[Word]:
    """Склеивает куски одного числа. Зазор считается от конца слова: "612" и "816,94" стоят через пробел."""
    ordered = sorted(words, key=lambda word: (round(word.y, 0), word.x))
    skip: set[int] = set()
    glued = []
    for index, word in enumerate(ordered):
        if index in skip:
            continue
        parts = [word]
        end = word.x1 or word.x
        head = word.text.strip().strip(",;")
        if word.kind == "date" or not re.fullmatch(r"\d{1,3}", head):
            glued.append(word)
            continue
        for follow in range(index + 1, len(ordered)):
            nxt = ordered[follow]
            gap = nxt.x - end
            if abs(nxt.y - word.y) > 2 or gap > 8 or gap < -1:
                break
            piece = nxt.text.strip().strip(",;")
            if nxt.kind == "date" or not re.fullmatch(r"\d{3}([.,]\d{2})?", piece):
                break
            parts.append(nxt)
            skip.add(follow)
            end = nxt.x1 or nxt.x
        if len(parts) == 1:
            glued.append(word)
            continue
        text = "".join(part.text for part in parts).replace(" ", "")
        kind, value = value_of(text)
        if value is None or kind == "date":
            glued.extend(parts)
            continue
        glued.append(Word(text, parts[0].x, parts[0].y, shape_of(text), kind, value, end))
    return glued


def _dehyphenate(words: list[Word]) -> list[Word]:
    """Склеивает перенос "кол-" + "во": куски одного слова не должны быть разными точками мешка."""
    ordered = sorted(words, key=lambda word: (round(word.y, 0), word.x))
    merged: list[Word] = []
    index = 0
    while index < len(ordered):
        word = ordered[index]
        if index + 1 < len(ordered) and word.kind == "word" and word.text.endswith("-"):
            nxt = ordered[index + 1]
            close = abs(nxt.y - word.y) <= 2 and 0 < nxt.x - word.x <= 36 and nxt.kind == "word"
            if close:
                text = word.text + nxt.text
                kind, value = value_of(text)
                merged.append(Word(text, word.x, word.y, shape_of(text), kind, value))
                index += 2
                continue
        merged.append(word)
        index += 1
    return merged


def columns_of(package: str, document: str, page: int, words: list[Word]) -> tuple[list[Column], dict[int, str]]:
    words = _dehyphenate(_glue(words))
    skip = _index_marks(words)
    numeric = [index for index, word in enumerate(words) if word.value is not None and index not in skip]
    if len(numeric) < 2:
        return [], {}
    # Одна колонка - числа, стоящие на одной вертикали. Допуск - ширина глифа, не слово из словаря.
    x_band = _bands([words[index].x for index in numeric], 14.0)
    by_x: dict[int, list[int]] = defaultdict(list)
    for local, index in enumerate(numeric):
        by_x[x_band[local]].append(index)
    identities: dict[int, str] = {}
    for index in numeric:
        key = int(round(words[index].y))
        identities.setdefault(key, _identity_near(words, words[index].y))
    bodies = []
    for indexes in by_x.values():
        if len(indexes) < 2:
            continue
        body = [words[index] for index in indexes]
        left, right = min(word.x for word in body), max(word.x for word in body)
        top = min(word.y for word in body)
        bodies.append((indexes, left, right, top))
    columns = []
    for indexes, left, right, top in bodies:
        center = (left + right) / 2
        owned = []
        for word in words:
            if word.kind != "word" or not (top - 120 <= word.y < top - 12):
                continue
            if not (left - 36 <= word.x <= right + 36):
                continue
            distance = abs(word.x - center)
            nearer = True
            for _, other_left, other_right, other_top in bodies:
                if other_top == top and other_left == left:
                    continue
                if not (other_top - 120 <= word.y < other_top - 12):
                    continue
                other_center = (other_left + other_right) / 2
                if abs(word.x - other_center) + 4 < distance:
                    nearer = False
                    break
            if nearer:
                owned.append(word)
        owned.sort(key=lambda word: -word.y)
        stack: list[Word] = []
        cursor = None
        for word in owned:
            if cursor is not None and cursor - word.y > 16:
                break
            stack.append(word)
            cursor = word.y
        bare = [word for word in stack if "(" not in word.text and ")" not in word.text]
        chosen = bare or stack
        chosen.sort(key=lambda word: (word.y, word.x))
        header_words = list(dict.fromkeys(word.text for word in chosen))
        header = " ".join(header_words)
        if not header:
            continue
        column = Column(package, document, page, header, _tokens(header))
        for index in indexes:
            word = words[index]
            column.cells[int(round(word.y))] = Cell(word.text, word.kind, float(word.value), word.y)
        columns.append(column)
    return columns, identities


def _identity_near(words: list[Word], y: float) -> str:
    near = [word for word in words if abs(word.y - y) <= 14]
    decimals = [word for word in near if word.kind == "decimal"]
    limit = min((word.x for word in decimals), default=10**9)
    names = [
        word.text for word in sorted(near, key=lambda item: item.x)
        if word.kind == "word" and word.x < limit
    ]
    return " ".join(names)


def _histogram(column: Column) -> np.ndarray:
    bins = {"date": 0.0, "decimal": 0.0, "integer": 0.0}
    for cell in column.cells.values():
        if cell.kind in bins:
            bins[cell.kind] += 1
    vector = np.array(list(bins.values()), dtype=float)
    total = vector.sum()
    return vector / total if total else vector


def _tokens(text: str) -> list[str]:
    return [token.lower().replace("ё", "е") for token in TOKEN.findall(text)]


def _bags(texts: list[str]) -> dict[str, np.ndarray]:
    """Вектор мешка: среднее векторов слов, вес слова - редкость среди мешков корпуса."""
    groups = [_tokens(text) for text in texts]
    seen: dict[str, int] = defaultdict(int)
    for group in groups:
        for token in set(group):
            seen[token] += 1
    token_vectors = _encode(list(seen))
    if not token_vectors:
        return {text: np.zeros(8) for text in texts}
    width = next(iter(token_vectors.values())).shape[0]
    total = len(groups) or 1
    out = {}
    for text, group in zip(texts, groups):
        acc = np.zeros(width)
        for token in group:
            weight = math.log((total + 1) / (seen[token] + 1)) + 1
            acc += weight * token_vectors[token]
        norm = np.linalg.norm(acc)
        out[text] = acc / norm if norm else acc
    return out


@functools.lru_cache(maxsize=1)
def _model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(ENCODER, device="cpu", local_files_only=True)


def _encode(texts: list[str]) -> dict[str, np.ndarray]:
    unique = sorted({text for text in texts if text})
    if not unique:
        return {}
    vectors = _model().encode(unique, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False)
    return {text: np.asarray(vector, dtype=float) for text, vector in zip(unique, vectors)}


def _cosine(left: np.ndarray, right: np.ndarray) -> float:
    return float(np.dot(left, right))


def _same_page(left: Column, right: Column) -> bool:
    return left.package == right.package and left.document == right.document and left.page == right.page


def _hist_cosine(left: Column, right: Column) -> float:
    one, two = _histogram(left), _histogram(right)
    if not one.any() or not two.any():
        return 0.0
    return float(one @ two)


def _token_score(left: Column, right: Column, vectors: dict[str, np.ndarray]) -> float:
    """Близость заголовков - лучшая пара содержательных слов, а не среднее всей фразы."""
    best = 0.0
    for one in left.tokens:
        if len(one) < 4 or one not in vectors:
            continue
        for two in right.tokens:
            if len(two) < 4 or two not in vectors:
                continue
            best = max(best, float(vectors[one] @ vectors[two]))
    return best


def _roles(columns: list[Column]) -> float:
    """Колонки одного вида значений связаны, если общее слово заголовка ближе, чем колонка другого вида на своей странице."""
    vectors = _encode([token for column in columns for token in column.tokens])
    count = len(columns)
    rival = [0.0] * count
    for left in range(count):
        for right in range(left + 1, count):
            if not _same_page(columns[left], columns[right]):
                continue
            if _hist_cosine(columns[left], columns[right]) >= 0.8:
                continue
            score = _token_score(columns[left], columns[right], vectors)
            rival[left] = max(rival[left], score)
            rival[right] = max(rival[right], score)
    parent = list(range(count))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    linked = []
    for left in range(count):
        for right in range(left + 1, count):
            if _same_page(columns[left], columns[right]):
                continue
            if _hist_cosine(columns[left], columns[right]) < 0.99:
                continue
            score = _token_score(columns[left], columns[right], vectors)
            if score < 0.92 or score <= rival[left] or score <= rival[right]:
                continue
            parent[find(right)] = find(left)
            linked.append(score)
    ranks = {}
    for index, column in enumerate(columns):
        root = find(index)
        ranks.setdefault(root, len(ranks))
        column.role = ranks[root]
    return float(np.median(linked)) if linked else 0.0


def _rows(columns: list[Column], identities: dict[tuple, str]) -> list[Row]:
    grouped: dict[tuple, Row] = {}
    for column in columns:
        for index, cell in column.cells.items():
            key = (column.package, column.document, column.page, index)
            identity = identities.get(key, "")
            if not identity:
                continue
            row = grouped.get(key)
            if row is None:
                row = Row(column.package, column.document, column.page, index, identity)
                grouped[key] = row
            row.values[column.role] = cell
    return [row for row in grouped.values() if row.values]


def _pairs(rows: list[Row]) -> list[dict]:
    by_package: dict[str, dict[str, list[Row]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        if row.vector is not None and np.linalg.norm(row.vector) > 0:
            by_package[row.package][row.document].append(row)
    found = []
    for package, documents in by_package.items():
        names = list(documents)
        for left_name in range(len(names)):
            for right_name in range(left_name + 1, len(names)):
                found.extend(_match(package, documents[names[left_name]], documents[names[right_name]]))
    return found


def _match(package: str, left_rows: list[Row], right_rows: list[Row]) -> list[dict]:
    if not left_rows or not right_rows:
        return []
    found = []
    roles = sorted({role for row in left_rows for role in row.values} & {role for row in right_rows for role in row.values})
    for role in roles:
        lefts = [row for row in left_rows if role in row.values]
        rights = [row for row in right_rows if role in row.values]
        found.extend(_match_role(package, role, lefts, rights))
    return found


def _duplicate_cut(scores: list[float]) -> float:
    """Порог склейки строк одной работы: разрыв между почти одинаковыми и остальными."""
    upper = sorted(score for score in scores if score >= 0.9)
    if len(upper) < 2:
        return 0.97
    best_gap = 0.0
    cut = 0.97
    for left, right in zip(upper, upper[1:]):
        gap = right - left
        if gap > best_gap:
            best_gap = gap
            cut = (left + right) / 2
    if best_gap < 0.03:
        return 0.97
    return max(cut, 0.93)


def _groups(rows: list[Row], role: int) -> list[dict]:
    usable = [row for row in rows if role in row.values and not row.values[role].vat and row.values[role].kind in ("decimal", "integer")]
    if not usable:
        return []
    scores = []
    pairs = []
    for left in range(len(usable)):
        for right in range(left + 1, len(usable)):
            if usable[left].page != usable[right].page:
                continue
            score = _cosine(usable[left].vector, usable[right].vector)
            scores.append(score)
            pairs.append((score, left, right))
    cut = _duplicate_cut(scores)
    parent = list(range(len(usable)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for score, left, right in pairs:
        if score >= cut:
            parent[find(right)] = find(left)
    buckets: dict[int, list[Row]] = defaultdict(list)
    for index, row in enumerate(usable):
        buckets[find(index)].append(row)
    groups = []
    for members in buckets.values():
        cells = [row.values[role] for row in members]
        if len({cell.kind for cell in cells}) != 1:
            continue
        vector = np.mean([row.vector for row in members], axis=0)
        norm = np.linalg.norm(vector)
        if not norm:
            continue
        name = max(members, key=lambda row: len(row.identity)).identity
        groups.append({
            "rows": members,
            "vector": vector / norm,
            "kind": cells[0].kind,
            "name": name,
            "value": float(sum(cell.value for cell in cells)),
        })
    return groups


def _assign(cost: list[list[float]]) -> list[tuple[int, int]]:
    """Назначение минимальной стоимости. Прямоугольная матрица дополняется до квадрата."""
    if not cost or not cost[0]:
        return []
    rows, cols = len(cost), len(cost[0])
    transposed = rows > cols
    matrix = [list(column) for column in zip(*cost)] if transposed else [list(row) for row in cost]
    height, width = (cols, rows) if transposed else (rows, cols)
    size = width
    inf = 1e9
    square = [[inf] * size for _ in range(size)]
    for i in range(height):
        for j in range(width):
            square[i][j] = matrix[i][j]
    dual_row = [0.0] * (size + 1)
    dual_col = [0.0] * (size + 1)
    match = [0] * (size + 1)
    way = [0] * (size + 1)
    for i in range(1, size + 1):
        match[0] = i
        column = 0
        minimum = [inf] * (size + 1)
        used = [False] * (size + 1)
        while True:
            used[column] = True
            row = match[column]
            delta = inf
            next_column = 0
            for candidate in range(1, size + 1):
                if used[candidate]:
                    continue
                current = square[row - 1][candidate - 1] - dual_row[row] - dual_col[candidate]
                if current < minimum[candidate]:
                    minimum[candidate] = current
                    way[candidate] = column
                if minimum[candidate] < delta:
                    delta = minimum[candidate]
                    next_column = candidate
            for candidate in range(size + 1):
                if used[candidate]:
                    dual_row[match[candidate]] += delta
                    dual_col[candidate] -= delta
                else:
                    minimum[candidate] -= delta
            column = next_column
            if match[column] == 0:
                break
        while True:
            previous = way[column]
            match[column] = match[previous]
            column = previous
            if column == 0:
                break
    pairs = []
    for column in range(1, size + 1):
        row = match[column]
        if row and row <= height and column <= width:
            pairs.append((row - 1, column - 1))
    if transposed:
        pairs = [(column, row) for row, column in pairs]
    return pairs


def _match_role(package: str, role: int, left_rows: list[Row], right_rows: list[Row]) -> list[dict]:
    left_groups = _groups(left_rows, role)
    right_groups = _groups(right_rows, role)
    if not left_groups or not right_groups:
        return []
    cost = []
    for left in left_groups:
        cost.append([1.0 - _cosine(left["vector"], right["vector"]) for right in right_groups])
    found = []
    for left_index, right_index in _assign(cost):
        left, right = left_groups[left_index], right_groups[right_index]
        score = 1.0 - cost[left_index][right_index]
        if score < 0.55 or left["kind"] != right["kind"] or len(_tokens(left["name"])) < 2:
            continue
        delta = abs(left["value"] - right["value"])
        tolerance = 1.0 if left["kind"] == "decimal" else 0.0
        if delta <= tolerance:
            continue
        found.append({
            "package": package,
            "role": role,
            "identity": round(score, 4),
            "name": left["name"][:80],
            "kind": left["kind"],
            "delta": round(delta, 2),
            "left": _side(left, role),
            "right": _side(right, role),
        })
    return found


def _mark_vat(columns: list[Column]) -> None:
    """Налог, который составляет шестую часть соседней суммы, не сравнивается как сама сумма."""
    by_page: dict[tuple, list[Cell]] = defaultdict(list)
    for column in columns:
        for cell in column.cells.values():
            if cell.kind == "decimal":
                by_page[(column.package, column.document, column.page)].append(cell)
    for cells in by_page.values():
        for tax in cells:
            for gross in cells:
                if gross is tax or gross.value <= tax.value or abs(tax.y - gross.y) > 18:
                    continue
                if abs(tax.value - gross.value / 6) <= 1:
                    tax.vat = True
                    gross.vat = True


def _side(group: dict, role: int) -> dict:
    cells = [row.values[role] for row in group["rows"]]
    head = group["rows"][0]
    return {
        "document": head.document,
        "page": head.page,
        "text": " + ".join(cell.text for cell in cells),
        "value": round(group["value"], 2),
        "parts": [round(cell.value, 2) for cell in cells],
    }


def _place(row: Row, cell: Cell) -> dict:
    return {
        "document": row.document,
        "page": row.page,
        "text": cell.text,
        "value": cell.value if cell.kind != "date" else _iso(cell.value),
    }


def _iso(ordinal: float) -> str:
    stamp = date.fromordinal(int(ordinal))
    return f"{stamp.day:02d}.{stamp.month:02d}.{stamp.year}"


def build(packages: list[tuple[str, list[Path]]]) -> dict:
    columns: list[Column] = []
    identity_at: dict[tuple, str] = {}
    for package, paths in packages:
        for path in paths:
            try:
                pages = read_words(path)
            except Exception:
                continue
            for number, words in pages:
                page_columns, identities = columns_of(package, path.name, number, words)
                columns.extend(page_columns)
                for index, text in identities.items():
                    identity_at[(package, path.name, number, index)] = text
    if not columns:
        return {"encoder": ENCODER, "columns": 0, "roles": 0, "coboundaries": []}
    identities = _bags(list(identity_at.values()))
    empty = np.zeros(next(iter(identities.values())).shape) if identities else np.zeros(8)
    cutoff = _roles(columns)
    _mark_vat(columns)
    rows = _rows(columns, identity_at)
    for row in rows:
        row.vector = identities.get(row.identity, empty)
    coboundaries = _pairs(rows)
    sizes: dict[int, int] = defaultdict(int)
    samples: dict[int, list[str]] = defaultdict(list)
    for column in columns:
        sizes[column.role] += 1
        if len(samples[column.role]) < 4 and column.header not in samples[column.role]:
            samples[column.role].append(column.header)
    return {
        "encoder": ENCODER,
        "columns": len(columns),
        "roles": len(sizes),
        "merge_cosine": round(cutoff, 4),
        "role_sizes": [
            {"role": role, "columns": sizes[role], "headers": samples[role]}
            for role in sorted(sizes, key=lambda item: -sizes[item])
        ],
        "coboundaries": coboundaries,
    }


def packages() -> list[tuple[str, list[Path]]]:
    found = []
    if SYNTH.exists():
        for folder in sorted(path for path in SYNTH.iterdir() if path.is_dir()):
            found.append((folder.name, sorted(folder.glob("*.pdf"))))
    for spec in PACKAGES:
        folder = INPUT / spec["folder"]
        found.append((spec["id"], sorted(folder.glob("*.pdf"))))
    return found


def main() -> None:
    report = build(packages())
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "space.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        "columns", report["columns"],
        "roles", report["roles"],
        "merge", report.get("merge_cosine"),
        "coboundaries", len(report["coboundaries"]),
        "->", path,
    )


if __name__ == "__main__":
    main()
