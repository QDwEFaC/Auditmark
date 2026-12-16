"""Морфизм деревьев пунктов, кограница полей и время жизни ребра.

Дерево одного документа собирается из номера: 6.29 лежит под 6.
Между документами проводится частичное отношение.
Вдоль ребра считается разность полей.
Время жизни ребра равно зазору между его оценкой и оценкой соперника
за ту же вершину в том же документе-партнере.

Пакет, период и строки итога этот модуль не читает.
Рабочий src/match не меняется.

Запуск из корня проекта:

    uv run python -m experiments.match.morphism

Запись прогона пишется в out/morphism.json. Каталог out в репозиторий не входит.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from experiments.match.common import flatten, judge, load_limits, load_pairs

MODEL = None

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "out" / "morphism.json"

_REPORT = "report"
_SKIP_DOCUMENTS = {"expense"}
_MONTHS = "янв фев мар апр май июн июл авг сен окт ноя дек".split()
_STOP = {
    "для", "или", "при", "под", "над", "без", "про", "это", "как", "что",
    "его", "ее", "их", "все", "тот", "так",
}
_ENDINGS = (
    "иями", "ями", "ами", "ого", "ему", "ому", "ыми", "ими",
    "ах", "ях", "ов", "ев", "ий", "ый", "ой", "ая", "яя", "ое", "ее",
    "ые", "ие", "ом", "ем", "ам", "ям", "ую", "юю", "ою", "ею", "ия", "ья",
    "ей", "ий", "а", "я", "ы", "и", "е", "о", "у", "ю",
)
_NUMBER_PREFIX = re.compile(r"^(?:(?:задача|зад|пункт|раздел)\b\.?\s*|п\.\s*)+")
_DAY = re.compile(r"(\d{1,2})\s*([а-я]+)\s*(\d{4})|(\d{1,2})\.(\d{1,2})\.(\d{2,4})")
_TOKEN = re.compile(r"[0-9a-zа-я]+", re.IGNORECASE)
_NAME = re.compile(r"[a-zа-я]{2}", re.IGNORECASE)

_TEXT_AGREES = 0.2
_MIN_SHARED = 2


def similarity(left: dict, right: dict) -> float:
    """Близость названий по общим основам слов."""
    return _dice(_stems(left), _stems(right))


def run(items: list[dict], limits: dict) -> list[dict]:
    """Спроецировать морфизм в список связей формы Alignment."""
    edges = relate(items, limits)
    return _project(edges, _nodes(items), limits)


def relate(items: list[dict], limits: dict) -> list[dict]:
    """Построить ребра: оценка, рождение, смерть, жизнь и кограница."""
    nodes = _nodes(items)
    rough = []
    for left, right in _pairs(nodes):
        text = similarity(left["item"], right["item"])
        same = bool(left["number"]) and left["number"] == right["number"]
        score = _score(same, text, limits)
        if score <= 0.0:
            continue
        rough.append(_edge(left, right, text, same, score))
    _lifetime(rough)
    _choose(rough)
    return rough


def _score(same: bool, text: float, limits: dict) -> float:
    if same and text >= _TEXT_AGREES:
        return round(min(float(limits["rule_confidence"]), 0.8 + 0.15 * text), 3)
    if same:
        low = float(limits["manual_review_below"])
        high = float(limits["match_same_work_min_score"])
        return round((low + high) / 2, 3)
    if text < _TEXT_AGREES:
        return 0.0
    return round(min(text, float(limits["manual_review_below"])), 3)


def _edge(left: dict, right: dict, text: float, same: bool, score: float) -> dict:
    residue = _residue(left["item"], right["item"], text)
    return {
        "left_id": left["item"]["item_id"],
        "right_id": right["item"]["item_id"],
        "left_document": left["item"]["document_id"],
        "right_document": right["item"]["document_id"],
        "left_number": left["number"],
        "right_number": right["number"],
        "parent_left": left["parent"],
        "parent_right": right["parent"],
        "parent_preserved": left["parent"] == right["parent"],
        "text": text,
        "same_number": same,
        "score": score,
        "birth": 0.0,
        "death": score,
        "life": score,
        "selected": False,
        "relation": None,
        "residue": residue,
        "field_mismatches": [],
        "left": left,
        "right": right,
    }


def _lifetime(edges: list[dict]) -> None:
    """Соперник занимает ту же вершину и тот же документ на другом конце."""
    for edge in edges:
        rival = 0.0
        for other in edges:
            if other is edge:
                continue
            if _rivals(edge, other):
                rival = max(rival, other["score"])
        edge["birth"] = round(rival, 3)
        edge["death"] = edge["score"]
        edge["life"] = round(max(0.0, edge["death"] - edge["birth"]), 3)


def _rivals(edge: dict, other: dict) -> bool:
    left_busy = edge["left_id"] in (other["left_id"], other["right_id"])
    right_busy = edge["right_id"] in (other["left_id"], other["right_id"])
    if left_busy == right_busy:
        return False
    if left_busy:
        return _other_document(other, edge["left_id"]) == edge["right_document"]
    return _other_document(other, edge["right_id"]) == edge["left_document"]


def _other_document(edge: dict, item_id: str) -> str:
    if edge["left_id"] == item_id:
        return edge["right_document"]
    return edge["left_document"]


def _choose(edges: list[dict]) -> None:
    taken: dict[str, set[str]] = {}
    ordered = sorted(edges, key=lambda edge: (-edge["life"], -edge["score"], edge["left_id"], edge["right_id"]))
    for edge in ordered:
        if not _free(taken, edge):
            continue
        if not edge["same_number"] and _shared(edge["left"], edge["right"]) < _MIN_SHARED:
            continue
        edge["selected"] = True
        _take(taken, edge)
        edge["relation"] = _relation(edge)
        if edge["relation"] == "same_work":
            edge["field_mismatches"] = _mismatches(edge["residue"])


def _free(taken: dict[str, set[str]], edge: dict) -> bool:
    left = taken.get(edge["left_id"], set())
    right = taken.get(edge["right_id"], set())
    return edge["right_document"] not in left and edge["left_document"] not in right


def _take(taken: dict[str, set[str]], edge: dict) -> None:
    taken.setdefault(edge["left_id"], set()).add(edge["right_document"])
    taken.setdefault(edge["right_id"], set()).add(edge["left_document"])


def _relation(edge: dict) -> str:
    if edge["same_number"] and edge["text"] >= _TEXT_AGREES:
        return "same_work"
    return "uncertain"


def _project(edges: list[dict], nodes: list[dict], limits: dict) -> list[dict]:
    alignments = []
    covered_report: set[str] = set()
    for edge in edges:
        if not edge["selected"] or edge["relation"] is None:
            continue
        if _REPORT in (edge["left_document"], edge["right_document"]):
            covered_report.add(edge["left_id"])
            covered_report.add(edge["right_id"])
        _add(
            alignments,
            edge["relation"],
            [edge["left_id"], edge["right_id"]],
            edge["score"],
            _note(edge),
            edge["field_mismatches"],
        )
    rule = float(limits["rule_confidence"])
    for node in nodes:
        if node["item"]["item_id"] in covered_report:
            continue
        if node["item"]["document_id"] == _REPORT:
            _add(alignments, "extra_in_report", [node["item"]["item_id"]], rule, _alone(node, False), [])
        else:
            _add(alignments, "missing_in_report", [node["item"]["item_id"]], rule, _alone(node, True), [])
    return alignments


def _note(edge: dict) -> str:
    life = edge["life"]
    if edge["relation"] == "same_work":
        return f"Номер {edge['left_number']} совпадает, жизнь ребра {life}"
    if edge["same_number"]:
        return f"Номер {edge['left_number']} совпадает, пересечения названий нет, жизнь ребра {life}"
    return f"Номера разные, оценка {edge['score']}, жизнь ребра {life}"


def _alone(node: dict, missing: bool) -> str:
    title = node["text"] or node["item"].get("quote") or node["item"]["item_id"]
    short = title if len(title) <= 80 else title[:80].rstrip()
    if missing:
        return f"В отчете нет работы \"{short}\""
    return f"В отчете есть работа без пары во входных документах: \"{short}\""


def _nodes(items: list[dict]) -> list[dict]:
    nodes = []
    for item in items:
        if not _usable(item):
            continue
        text = item.get("title") or item.get("quote") or ""
        if not _NAME.search(_fold(text)):
            continue
        number = _number(item.get("task_number"))
        nodes.append(
            {
                "item": item,
                "number": number,
                "parent": _parent(number),
                "text": text,
            }
        )
    return nodes


def _pairs(nodes: list[dict]):
    for index, left in enumerate(nodes):
        for right in nodes[index + 1 :]:
            if left["item"]["document_id"] == right["item"]["document_id"]:
                continue
            yield left, right


def _usable(item: dict) -> bool:
    return not item.get("is_total") and item.get("document_id") not in _SKIP_DOCUMENTS


def _residue(left: dict, right: dict, text: float) -> dict:
    return {
        "title": round(1.0 - text, 3),
        "deadline": _field_gap(left, right, "deadline", _same_deadline),
        "category": _field_gap(left, right, "category", _same_plain),
    }


def _field_gap(left: dict, right: dict, key: str, same) -> int:
    first, second = left.get(key), right.get(key)
    if not first or not second:
        return 0
    return 0 if same(first, second) else 1


def _mismatches(residue: dict) -> list[str]:
    found = []
    if residue["deadline"]:
        found.append("deadline_mismatch")
    if residue["category"]:
        found.append("category_mismatch")
    return found


def _number(value) -> str:
    if value is None:
        return ""
    number = _NUMBER_PREFIX.sub("", str(value).strip().lower())
    number = re.sub(r"(\d),(\d)", r"\1.\2", number)
    number = re.sub(r"\s+", "", number).strip(".")
    return number


def _parent(number: str) -> str:
    if "." not in number:
        return ""
    parent, _index = number.rsplit(".", 1)
    return parent


def _stems(item: dict) -> list[str]:
    text = item.get("title") or item.get("quote") or ""
    stems = []
    for word in _TOKEN.findall(_fold(text)):
        if word in _STOP or len(word) < 4:
            continue
        stems.append(_stem(word))
    return stems


def _stem(word: str) -> str:
    for ending in _ENDINGS:
        if word.endswith(ending) and len(word) - len(ending) >= 4:
            return word[: -len(ending)]
    return word


def _shared(left: dict, right: dict) -> int:
    used = set()
    shared = 0
    for word in _stems(left["item"]):
        for index, other in enumerate(_stems(right["item"])):
            if index not in used and _same_word(word, other):
                used.add(index)
                shared += 1
                break
    return shared


def _dice(left: list[str], right: list[str]) -> float:
    if not left or not right:
        return 0.0
    used = set()
    shared = 0
    for word in left:
        for index, other in enumerate(right):
            if index not in used and _same_word(word, other):
                used.add(index)
                shared += 1
                break
    return round(2 * shared / (len(left) + len(right)), 3)


def _same_word(left: str, right: str) -> bool:
    common = 0
    for first, second in zip(left, right):
        if first != second:
            break
        common += 1
    return common >= 4 and common >= 0.7 * min(len(left), len(right))


def _same_deadline(left, right) -> bool:
    days = [_day(left), _day(right)]
    if all(days):
        return days[0] == days[1]
    return _plain(left) == _plain(right)


def _same_plain(left, right) -> bool:
    return _plain(left) == _plain(right)


def _day(value) -> str | None:
    found = _DAY.search(_fold(str(value)))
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


def _plain(value) -> str:
    return " ".join(_fold(str(value)).split())


def _fold(text: str) -> str:
    return text.lower().replace("\u0451", "е")


def _add(alignments: list[dict], relation: str, item_ids: list[str], score: float, note: str, mismatches: list[str]) -> None:
    alignments.append(
        {
            "alignment_id": f"morphism-{len(alignments) + 1}",
            "relation": relation,
            "item_ids": item_ids,
            "score": score,
            "note": note,
            "field_mismatches": mismatches,
        }
    )


def _public_edge(edge: dict) -> dict:
    return {
        "left_id": edge["left_id"],
        "right_id": edge["right_id"],
        "left_document": edge["left_document"],
        "right_document": edge["right_document"],
        "left_number": edge["left_number"],
        "right_number": edge["right_number"],
        "parent_left": edge["parent_left"],
        "parent_right": edge["parent_right"],
        "parent_preserved": edge["parent_preserved"],
        "text": edge["text"],
        "same_number": edge["same_number"],
        "score": edge["score"],
        "birth": edge["birth"],
        "death": edge["death"],
        "life": edge["life"],
        "selected": edge["selected"],
        "relation": edge["relation"],
        "residue": edge["residue"],
        "field_mismatches": list(edge["field_mismatches"]),
    }


def _public_node(node: dict) -> dict:
    return {
        "item_id": node["item"]["item_id"],
        "document_id": node["item"]["document_id"],
        "number": node["number"],
        "parent": node["parent"],
    }


def main() -> None:
    cases = load_pairs()
    limits = load_limits()
    items = flatten(cases)
    edges = relate(items, limits)
    alignments = _project(edges, _nodes(items), limits)
    judged = []
    for case in cases:
        text_score = None
        if case.get("right") is not None:
            text_score = similarity(case["left"], case["right"])
        judged.append(judge(case, alignments, limits, text_score))
    passed = sum(1 for item in judged if item["ok"])
    record = {
        "date": date.today().isoformat(),
        "approach": "morphism",
        "model": MODEL,
        "command": "uv run python -m experiments.match.morphism",
        "passed": passed,
        "failed": len(judged) - passed,
        "cases": judged,
        "nodes": [_public_node(node) for node in _nodes(items)],
        "edges": [_public_edge(edge) for edge in edges],
        "alignments": alignments,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for item in judged:
        mark = "ok" if item["ok"] else "fail"
        print(f"{mark}  {item['case_id']}: {item['relation']}  score={item['score']}")
    print(f"{passed}/{len(judged)}  {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
