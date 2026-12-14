import functools
import json
import os
import re
from collections import Counter
from itertools import combinations
from pathlib import Path

from contracts import Alignment, DocumentRole, FieldMismatch, Relation, WorkItem

THRESHOLDS = Path(__file__).resolve().parents[2] / "sch" / "thresholds.json"
MODELS = Path(__file__).resolve().parents[2] / "sch" / "embeddings.json"

TITLE_MIN_SIMILARITY = 0.5
NUMBER_ADVANTAGE = 0.25
LOOK_ALIKE_MIN_SIMILARITY = 0.4
PARALLEL_SECTION_MIN_PAIRS = 2
PARALLEL_SECTION_SHARE = 0.5
INSIDE_MIN_WORDS = 3
CLOSEST_LINK_GAP = 0.05

EMBEDDINGS_FLAG = "AUDITMARK_EMBEDDINGS"
EMBEDDING_MODEL_FLAG = "AUDITMARK_EMBEDDING_MODEL"
GAP_MAX_SCORE = 0.5
MODEL_LINK_MIN_SCORE = 0.9

_ROLE_ORDER = {
    DocumentRole.APPLICATION: 0,
    DocumentRole.SPECIFICATION: 1,
    DocumentRole.CALCULATION: 2,
    DocumentRole.REPORT: 3,
}
_WORK_ROLES = set(_ROLE_ORDER)
_INPUT_ROLES = _WORK_ROLES - {DocumentRole.REPORT}
_PLANNING_ROLES = {DocumentRole.APPLICATION, DocumentRole.SPECIFICATION}
_NUMBER_PREFIX = re.compile(r"^(?:(?:задача|зад|пункт|раздел)\b\.?\s*|п\.\s*|№\s*)+")
_TOKEN = re.compile(r"[0-9a-zа-яё]+", re.IGNORECASE)
_NAME = re.compile(r"[a-zа-яё]{2}", re.IGNORECASE)
_PREPOSITIONS = "в и с к у о".split()
_FIELD_LABELS = {
    FieldMismatch.ID: "номер",
    FieldMismatch.TITLE: "название",
    FieldMismatch.DEADLINE: "срок",
    FieldMismatch.CATEGORY: "категория",
}
_MONTHS = "янв фев мар апр май июн июл авг сен окт ноя дек".split()
_DAY = re.compile(r"(\d{1,2})\s*([а-я]+)\s*(\d{4})|(\d{1,2})\.(\d{1,2})\.(\d{2,4})")


def embedding_model() -> dict:
    registry = json.loads(MODELS.read_text(encoding="utf-8"))
    name = os.environ.get(EMBEDDING_MODEL_FLAG) or registry["default"]
    settings = registry["models"].get(name)
    if settings is None:
        known = ", ".join(sorted(registry["models"]))
        raise ValueError(
            f"Модель {name} не описана в sch/embeddings.json. Известные модели: {known}. "
            "Шкалу новой модели подбирает uv run python -m experiments.match.calibrate <имя модели>"
        )
    floor = float(settings["floor"])
    ceiling = float(settings["ceiling"])
    if not floor < ceiling:
        raise ValueError(f"В sch/embeddings.json у модели {name} floor должен быть меньше ceiling")
    return {"name": name, "floor": floor, "ceiling": ceiling, "prefix": settings.get("prefix", "")}


@functools.lru_cache(maxsize=2)
def _embedding_model(name: str):
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as error:
        raise ImportError(
            "Для AUDITMARK_EMBEDDINGS=1 нужен sentence-transformers: uv sync"
        ) from error

    try:
        return SentenceTransformer(name, local_files_only=True)
    except OSError:
        return SentenceTransformer(name)


class _Meaning:
    def __init__(self, texts: list[str]) -> None:
        self.model = embedding_model()
        texts = sorted(set(texts))
        vectors = _embedding_model(self.model["name"]).encode(
            [self.model["prefix"] + text for text in texts],
            normalize_embeddings=True,
            convert_to_numpy=True,
        )
        self.vectors = dict(zip(texts, vectors))

    def __call__(self, left: str | None, right: str | None) -> float:
        if not left or not right:
            return 0.0
        cosine = float(self.vectors[left] @ self.vectors[right])
        score = (cosine - self.model["floor"]) / (self.model["ceiling"] - self.model["floor"])
        return round(min(max(score, 0.0), 1.0), 3)


class _Matcher:
    def __init__(self, work_items: list[WorkItem]) -> None:
        limits = json.loads(THRESHOLDS.read_text(encoding="utf-8"))
        self.same_min = float(limits["match_same_work_min_score"])
        self.review_below = float(limits["manual_review_below"])
        self.rows = sorted(
            _rows(work_items),
            key=lambda row: (_ROLE_ORDER[row["role"]], row["item"]["document_id"]),
        )
        self.meaning = _Meaning(_texts(self.rows)) if os.environ.get(EMBEDDINGS_FLAG) == "1" else None
        self.numbered = {}
        for row in self.rows:
            if row["number"]:
                self.numbered.setdefault(row["number"], []).append(row)

        self.links = []
        self.hard = set()
        self.partner = {}
        self.anchored = set()
        self.mates = {}
        self.shared = set()
        self.deferred = []

        self.pairs = list(_pairs(self.rows))
        self.overlap = {}
        self.sense = {}
        self.power = {}
        self.text = {}
        for left, right in self.pairs:
            key = _key(left, right)
            overlap = self.overlap[key] = _similarity(left["words"], right["words"])
            sense = self.sense[key] = self.meaning(left["text"], right["text"]) if self.meaning else 0.0
            self.text[key] = max(overlap, sense)
            if overlap >= self.same_min or sense >= MODEL_LINK_MIN_SCORE:
                self.hard.add(key)
                self.power[key] = self.text[key]
            else:
                self.power[key] = self.same_min if _inside(left["words"], right["words"]) else 0.0

    def run(self) -> list[Alignment]:
        self.by_number()
        self.by_text()
        self.resolve()
        return self.review()

    def by_number(self) -> None:
        rival = self.rivals()
        conflicts = []
        for left, right in self.pairs:
            if not _same_number(left, right):
                continue
            key = _key(left, right)
            if _conflict(left["text"], right["text"]):
                conflicts.append((left, right))
            elif self.text[key] >= self.same_min:
                self.tie(left, right)
            elif (score := self.gap(left, right)) is not None:
                self.links.append((left, right, _aside(left, right, score)))
            elif self.rivaled(left, right, rival):
                self.deferred.append((left, right))
            elif self.apart(left, right):
                self.links.append((left, right, _doubt(left, right, self.text[key], "а названия не похожи")))
            else:
                self.tie(left, right)

        for left, right in conflicts:
            key = _key(left, right)
            if self.overlap[key] >= LOOK_ALIKE_MIN_SIMILARITY and _same_numbering(left, right, self.shared):
                score = (self.review_below + self.same_min) / 2
                link = _same_work(left, right, score, self.shared, "", FieldMismatch.TITLE)
                self.links.append((left, right, link))
                self.tie_partner(left, right)
            else:
                why = "а в названиях разные обозначения"
                self.links.append((left, right, _doubt(left, right, self.text[key], why)))

    def rivals(self) -> dict[tuple[str, str], float]:
        rival = {}
        for left, right in self.pairs:
            key = _key(left, right)
            if key not in self.hard or _same_number(left, right):
                continue
            for side in _sides(left, right):
                rival[side] = max(rival.get(side, 0.0), self.power[key])
        return rival

    def by_text(self) -> None:
        closest = {}
        candidates = []
        for left, right in self.pairs:
            key = _key(left, right)
            if not self.power[key] or _same_number(left, right) or _conflict(left["text"], right["text"]):
                continue
            candidates.append((left, right, self.power[key]))
            for side in _sides(left, right):
                closest[side] = max(closest.get(side, 0.0), self.power[key])

        candidates.sort(key=lambda candidate: -candidate[2])
        for left, right, power in candidates:
            key = _key(left, right)
            if self.anchored_to(left, right) or _shadowed(left, right, power, closest):
                continue
            if not self.joins(left, right):
                continue
            kind = "близки по смыслу" if self.sense[key] > self.overlap[key] else "совпадают"
            share = round(self.text[key] * 100)
            if self.overlap[key] < self.same_min and _inside(left["words"], right["words"]):
                why = f"Короткое название входит в длинное, формулировки {kind} на {share}%"
            else:
                why = f"Формулировки {kind} на {share}%"
            self.links.append((left, right, _same_work(left, right, max(self.text[key], power), self.shared, why)))
            self.bind(left, right)

    def resolve(self) -> None:
        for left, right in self.deferred:
            if self.bound(left, right):
                why = "а по названиям ближе другие работы"
                self.links.append((left, right, _doubt(left, right, self.text[_key(left, right)], why)))
            else:
                self.tie(left, right)

    def review(self) -> list[Alignment]:
        alignments = [alignment for _, _, alignment in self.links]
        group = {row["item"]["item_id"]: row["item"]["item_id"] for row in self.rows}
        covered = set()
        for left, right, alignment in self.links:
            if DocumentRole.REPORT in (left["role"], right["role"]):
                covered.update(alignment["item_ids"])
            elif alignment["relation"] == Relation.SAME_WORK:
                group[_root(group, right["item"]["item_id"])] = _root(group, left["item"]["item_id"])

        inputs = [row for row in self.rows if row["role"] in _INPUT_ROLES]
        reports = [row for row in self.rows if row["role"] == DocumentRole.REPORT]
        works = {}
        for row in inputs:
            works.setdefault(_root(group, row["item"]["item_id"]), []).append(row)
        open_works = [lines for lines in works.values() if all(row["item"]["item_id"] not in covered for row in lines)]
        free_reports = [row for row in reports if row["item"]["item_id"] not in covered]

        taken = set()
        for kind, score, row, report in self.hints(open_works, free_reports):
            key = _root(group, row["item"]["item_id"])
            if key in taken or report["item"]["item_id"] in taken:
                continue
            taken.update((key, report["item"]["item_id"]))
            alignments.append(_look_alike(row, report, score, kind))

        for lines in open_works:
            if _root(group, lines[0]["item"]["item_id"]) in taken:
                continue
            closest = max(
                (self.overlap.get(_key(row, report), 0.0) for row in lines for report in reports),
                default=0.0,
            )
            note = f"В отчете нет работы «{_short(_title(lines))}»"
            number = next((row["number"] for row in lines if row["number"]), None)
            if number:
                note += f" (задача {number})"
            score = round(1 - closest, 3)
            alignments.append(_alignment(Relation.MISSING_IN_REPORT, lines, score, note))

        for report in free_reports:
            if report["item"]["item_id"] in taken:
                continue
            closest = max((self.overlap.get(_key(row, report), 0.0) for row in inputs), default=0.0)
            note = "В отчете работа, которой нет в заявке, калькуляции и постановке: " f"«{_short(_title([report]))}»"
            alignments.append(_alignment(Relation.EXTRA_IN_REPORT, [report], round(1 - closest, 3), note))
        return alignments

    def hints(self, open_works: list[list[dict]], free_reports: list[dict]) -> list[tuple]:
        hints = []
        counts, alike = Counter(), Counter()
        placed = []
        for group in open_works:
            for report in free_reports:
                lines = [line for line in group if line["item"]["document_id"] != report["item"]["document_id"]]
                if not lines:
                    continue
                row = self.nearest(lines, report, self.overlap)
                if self.overlap[_key(row, report)] >= LOOK_ALIKE_MIN_SIMILARITY:
                    hints.append((2, max(self.text[_key(line, report)] for line in lines), row, report))
                same_place = [
                    line
                    for line in lines
                    if line["place"][1]
                    and line["place"][1] == report["place"][1]
                    and line["number"] != report["number"]
                ]
                if same_place:
                    sections = (same_place[0]["place"][0], report["place"][0])
                    placed.append((sections, lines, same_place, report))
                    counts[sections] += 1
                    alike[sections] += any(_shared(line["words"], report["words"]) for line in same_place)
        for sections, lines, same_place, report in placed:
            if counts[sections] < PARALLEL_SECTION_MIN_PAIRS:
                continue
            if alike[sections] < PARALLEL_SECTION_SHARE * counts[sections]:
                continue
            score = max(self.text[_key(line, report)] for line in lines)
            hints.append((1, score, self.nearest(same_place, report, self.text), report))
        hints.sort(key=lambda hint: (hint[0], -hint[1], hint[2]["item"]["item_id"], hint[3]["item"]["item_id"]))
        return hints

    def nearest(self, lines: list[dict], report: dict, scores: dict) -> dict:
        return min(
            lines,
            key=lambda line: (-scores[_key(line, report)], _ROLE_ORDER[line["role"]], line["item"]["item_id"]),
        )

    def tie(self, left: dict, right: dict) -> None:
        score = max(self.text[_key(left, right)], self.same_min)
        why = f"Совпадает номер задачи {left['number']}"
        self.links.append((left, right, _same_work(left, right, score, self.shared, why)))
        self.tie_partner(left, right)
        a, b = left["item"]["item_id"], right["item"]["item_id"]
        self.mates.setdefault(a, []).append(right)
        self.mates.setdefault(b, []).append(left)
        documents = (left["item"]["document_id"], right["item"]["document_id"])
        self.shared.add(frozenset(documents))

    def tie_partner(self, left: dict, right: dict) -> None:
        self.bind(left, right)
        self.anchored.update(_sides(left, right))

    def bind(self, left: dict, right: dict) -> None:
        for item_id, document_id in _sides(left, right):
            self.partner.setdefault(item_id, set()).add(document_id)

    def anchored_to(self, left: dict, right: dict) -> bool:
        return any(side in self.anchored for side in _sides(left, right))

    def bound(self, left: dict, right: dict) -> bool:
        return any(document_id in self.partner.get(item_id, ()) for item_id, document_id in _sides(left, right))

    def rivaled(self, left: dict, right: dict, rival: dict) -> bool:
        strongest = max(rival.get(side, 0.0) for side in _sides(left, right))
        return strongest > self.text[_key(left, right)] + NUMBER_ADVANTAGE

    def joins(self, left: dict, right: dict) -> bool:
        for row, other in ((left, right), (right, left)):
            joined = self.mates.get(row["item"]["item_id"], [])
            if joined and not any(self.power.get(_key(other, mate), 0.0) for mate in joined):
                return False
        return True

    def apart(self, left: dict, right: dict) -> bool:
        key = _key(left, right)
        if self.overlap[key] >= TITLE_MIN_SIMILARITY:
            return False
        roles = {left["role"], right["role"]}
        if DocumentRole.REPORT not in roles:
            return True
        if self.overlap[key] == 0.0 and not roles & _PLANNING_ROLES:
            return True
        return any(
            self.text.get(_key(a, b), 0.0) >= self.same_min
            for a, b in combinations(self.numbered[left["number"]], 2)
            if DocumentRole.REPORT in (a["role"], b["role"])
        )

    def gap(self, left: dict, right: dict) -> float | None:
        if self.meaning is None:
            return None
        if left["role"] == DocumentRole.REPORT:
            left, right = right, left
        if left["role"] == DocumentRole.REPORT or right["role"] != DocumentRole.REPORT:
            return None
        requirement = _brief(left, "result_requirements")
        completed = _brief(right, "completed_work")
        if not requirement or not completed:
            return None
        score = self.meaning(requirement, completed)
        words = _similarity(_words(requirement), _words(completed))
        titled = self.sense[_key(left, right)] >= GAP_MAX_SCORE
        if titled or words >= LOOK_ALIKE_MIN_SIMILARITY or score >= GAP_MAX_SCORE:
            return None
        return score


def match(work_items: list[WorkItem]) -> list[Alignment]:
    return _Matcher(work_items).run()


def _rows(work_items: list[WorkItem]) -> list[dict]:
    rows = []
    for item in work_items:
        role = _role(item)
        if item["is_total"] or role not in _WORK_ROLES:
            continue
        number = _task_number(item["task_number"])
        text = item["title"] or item["quote"] or ""
        if _NAME.search(text):
            rows.append(
                {
                    "item": item,
                    "role": role,
                    "number": number,
                    "words": _words(text),
                    "place": _place(number),
                    "text": text,
                }
            )
    return rows


def _alignment(relation: Relation, rows: list[dict], score: float, note: str, mismatches=()) -> Alignment:
    ids = [row["item"]["item_id"] for row in rows]
    return {
        "alignment_id": f"{relation.value}:{'+'.join(ids)}",
        "relation": relation,
        "item_ids": ids,
        "score": score,
        "note": note,
        "field_mismatches": list(mismatches),
    }


def _same_work(left: dict, right: dict, score: float, shared: set, why: str, renamed=None) -> Alignment:
    a, b = left["item"], right["item"]
    differences = []
    if renamed:
        differences.append((renamed, left["text"], right["text"]))
    elif left["number"] and right["number"] and left["number"] != right["number"]:
        if _same_numbering(left, right, shared):
            differences.append((FieldMismatch.ID, a["task_number"], b["task_number"]))
    for field, kind in (("deadline", FieldMismatch.DEADLINE), ("category", FieldMismatch.CATEGORY)):
        if a[field] and b[field] and not _same_field(field, a[field], b[field]):
            differences.append((kind, a[field], b[field]))
    note = why
    if differences:
        note = f"Одна работа «{_short(_title([left, right]))}»: " + "; ".join(
            f"{_FIELD_LABELS[kind]} {expected} в {a['document_id']}, {actual} в {b['document_id']}"
            for kind, expected, actual in differences
        )
    mismatches = [kind for kind, _, _ in differences]
    return _alignment(Relation.SAME_WORK, [left, right], round(score, 3), note, mismatches)


def _aside(left: dict, right: dict, score: float) -> Alignment:
    note = (
        "Постановка и результат расходятся по смыслу: "
        f"«{_short(_title([left]))}» и «{_short(_title([right]))}»"
    )
    return _alignment(Relation.UNCERTAIN, [left, right], score, note)


def _doubt(left: dict, right: dict, score: float, why: str) -> Alignment:
    note = (
        f"Номер задачи {left['number']} совпадает, {why}: "
        f"«{_short(_title([left]))}» и «{_short(_title([right]))}»"
    )
    return _alignment(Relation.UNCERTAIN, [left, right], score, note)


def _look_alike(row: dict, report: dict, score: float, kind: int) -> Alignment:
    numbers = [row["number"], report["number"]]
    titles = f": «{_short(_title([row]))}» и «{_short(_title([report]))}»"
    if kind == 1:
        note = (
            f"Разделы {row['place'][0]} и {report['place'][0]} идут параллельно, "
            f"задачи {numbers[0]} и {numbers[1]} на одном месте{titles}"
        )
    else:
        where = f" у задач {numbers[0]} и {numbers[1]}" if all(numbers) else ""
        note = f"Похожие названия{where}{titles}"
    return _alignment(Relation.UNCERTAIN, [row, report], score, note)


def _same_numbering(left: dict, right: dict, shared: set) -> bool:
    if left["role"] == right["role"]:
        return True
    return frozenset((left["item"]["document_id"], right["item"]["document_id"])) in shared


def _same_field(field: str, left, right) -> bool:
    if field == "deadline":
        days = [_day(left), _day(right)]
        if all(days):
            return days[0] == days[1]
    return _plain(left) == _plain(right)


def _day(value) -> str | None:
    found = _DAY.search(str(value).lower())
    if not found:
        return None
    if found.group(1):
        if found.group(2)[:3] not in _MONTHS:
            return None
        day = int(found.group(1))
        month = _MONTHS.index(found.group(2)[:3]) + 1
        year = found.group(3)
    else:
        day = int(found.group(4))
        month = int(found.group(5))
        year = found.group(6)
        year = year if len(year) == 4 else "20" + year
    if not 1 <= month <= 12 or not 1 <= day <= 31:
        return None
    return f"{year}-{month:02d}-{day:02d}"


def _brief(row: dict, field: str) -> str:
    title, extra = row["text"], row["item"][field] or ""
    if not title or not extra:
        return title or extra
    if title.lower() in extra.lower() or extra.lower() in title.lower():
        return title if len(title) >= len(extra) else extra
    return f"{title} {extra}"


def _texts(rows: list[dict]) -> list[str]:
    return [
        text
        for row in rows
        for text in (row["text"], _brief(row, "result_requirements"), _brief(row, "completed_work"))
        if text
    ]


def _pairs(rows: list[dict]):
    for left, right in combinations(rows, 2):
        if left["item"]["document_id"] == right["item"]["document_id"]:
            continue
        if left["role"] == right["role"] == DocumentRole.REPORT:
            continue
        yield left, right


def _key(left: dict, right: dict) -> tuple[str, str]:
    return tuple(sorted((left["item"]["item_id"], right["item"]["item_id"])))


def _sides(left: dict, right: dict) -> tuple[tuple[str, str], ...]:
    a, b = left["item"], right["item"]
    return ((a["item_id"], b["document_id"]), (b["item_id"], a["document_id"]))


def _same_number(left: dict, right: dict) -> bool:
    return bool(left["number"]) and left["number"] == right["number"]


def _role(item: WorkItem) -> DocumentRole | None:
    if item["document_id"] in DocumentRole:
        return DocumentRole(item["document_id"])
    if item["completed_work"]:
        return DocumentRole.REPORT
    if item["result_requirements"]:
        return DocumentRole.SPECIFICATION
    if item["is_total"] or item["labor_hours"] is not None or item["hourly_rate"] is not None:
        return DocumentRole.CALCULATION
    return None


def _task_number(raw) -> str | None:
    if raw is None:
        return None
    number = _NUMBER_PREFIX.sub("", str(raw).strip().lower())
    number = re.sub(r"(\d),(\d)", r"\1.\2", number)
    number = re.sub(r"\s+", "", number).strip(".")
    return number or None


def _place(number: str | None) -> tuple[str | None, str | None]:
    if not number or "." not in number:
        return None, None
    section, index = number.rsplit(".", 1)
    return section, index


def _words(title: str) -> list[str]:
    cleaned = re.sub(r"[^0-9a-zа-яё]+", " ", title.lower())
    return [word for word in cleaned.split() if len(word) > 3]


def _inside(left: list[str], right: list[str]) -> bool:
    short, long = sorted((left, right), key=len)
    return len(short) >= INSIDE_MIN_WORDS and _shared(short, long) == len(short)


def _shadowed(left: dict, right: dict, strength: float, closest: dict) -> bool:
    return any(closest[side] > strength + CLOSEST_LINK_GAP for side in _sides(left, right))


def _markers(title: str | None) -> tuple[set[str], set[str]]:
    letters, digits = set(), set()
    for position, token in enumerate(_TOKEN.findall(title or "")):
        if token.isdigit():
            digits.add(token)
        elif token.isascii() and len(token) <= 2:
            letters.add(token.lower())
        elif len(token) == 2 and token[0].isdigit() != token[1].isdigit():
            letters.add(token.lower())
        elif len(token) == 1 and position and token.isupper() and token.lower() not in _PREPOSITIONS:
            letters.add(token.lower())
    return letters, digits


def _conflict(left: str | None, right: str | None) -> bool:
    letters_a, digits_a = _markers(left)
    letters_b, digits_b = _markers(right)
    return bool(letters_a and letters_b and letters_a != letters_b) or bool(
        digits_a - digits_b and digits_b - digits_a
    )


def _same_word(left: str, right: str) -> bool:
    common = 0
    for a, b in zip(left, right):
        if a != b:
            break
        common += 1
    return common >= 4 and common >= 0.7 * min(len(left), len(right))


def _shared(left: list[str], right: list[str]) -> int:
    used = set()
    shared = 0
    for word in left:
        for index, other in enumerate(right):
            if index not in used and _same_word(word, other):
                used.add(index)
                shared += 1
                break
    return shared


def _similarity(left: list[str], right: list[str]) -> float:
    if not left or not right:
        return 0.0
    return round(2 * _shared(left, right) / (len(left) + len(right)), 3)


def _plain(value) -> str:
    return " ".join(str(value).lower().split())


def _short(text, limit: int = 80) -> str:
    flat = " | ".join(
        part.strip() for part in " ".join(str(text or "").split()).split("|") if part.strip()
    )
    return flat if len(flat) <= limit else flat[:limit].rstrip(" ,;:|.") + "…"


def _title(lines: list[dict]) -> str:
    for row in lines:
        if row["text"]:
            return row["text"]
    return lines[0]["item"]["quote"]


def _root(group: dict[str, str], key: str) -> str:
    while group[key] != key:
        group[key] = group[group[key]]
        key = group[key]
    return key
