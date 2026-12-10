"""Сравнение текстов без модели.

Одинаковый номер задачи дает same_work. Общие основы слов при разных номерах
дают uncertain. Часы и строки расходов не участвуют.
"""

from __future__ import annotations

import re

MODEL = None

_SKIP_DOCUMENTS = {"expense"}
_REPORT = "report"
_SHARED_STEMS = 2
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


def similarity(left: dict, right: dict) -> float:
    """Доля общих основ слов в двух названиях."""
    return _jaccard(_stems(left), _stems(right))


def run(items: list[dict], limits: dict) -> list[dict]:
    """Связать работы по номеру и по пересечению слов."""
    rule = float(limits["rule_confidence"])
    same_floor = float(limits["match_same_work_min_score"])
    sources = [item for item in items if _usable(item) and item["document_id"] != _REPORT]
    reports = [item for item in items if _usable(item) and item["document_id"] == _REPORT]
    used: set[str] = set()
    alignments: list[dict] = []

    for source in sources:
        numbered = [item for item in reports if _same_number(source, item)]
        if numbered:
            for report in numbered:
                used.add(report["item_id"])
                same_text = _stems(source) == _stems(report) and bool(_stems(source))
                score = rule if same_text else max(same_floor, 0.8)
                note = (
                    "Одинаковый номер и то же название."
                    if same_text
                    else "Одинаковый номер. Различие названия может быть перефразом."
                )
                _add(alignments, "same_work", [source["item_id"], report["item_id"]], score, note, _mismatches(source, report))
            continue
        close = [
            report
            for report in reports
            if report["item_id"] not in used and len(_stems(source) & _stems(report)) >= _SHARED_STEMS
        ]
        if close:
            report = max(close, key=lambda item: similarity(source, item))
            used.add(report["item_id"])
            _add(
                alignments,
                "uncertain",
                [source["item_id"], report["item_id"]],
                round(similarity(source, report), 3),
                "Номера разные, а в названиях есть общие слова.",
                [],
            )
            continue
        _add(
            alignments,
            "missing_in_report",
            [source["item_id"]],
            rule,
            "Номер есть во входном документе и отсутствует в отчете.",
            [],
        )

    for report in reports:
        if report["item_id"] in used:
            continue
        _add(
            alignments,
            "extra_in_report",
            [report["item_id"]],
            rule,
            "Номер есть в отчете и отсутствует во входных документах.",
            [],
        )
    return alignments


def _usable(item: dict) -> bool:
    return not item.get("is_total") and item.get("document_id") not in _SKIP_DOCUMENTS


def _same_number(left: dict, right: dict) -> bool:
    number = _number(left.get("task_number"))
    return bool(number) and number == _number(right.get("task_number"))


def _number(value: str | None) -> str:
    if not value:
        return ""
    return value.strip().rstrip(".").replace(" ", "")


def _mismatches(left: dict, right: dict) -> list[str]:
    found = []
    for key, name in (("deadline", "deadline_mismatch"), ("category", "category_mismatch")):
        first, second = left.get(key), right.get(key)
        if first and second and str(first).strip().lower() != str(second).strip().lower():
            found.append(name)
    return found


def _stems(item: dict) -> set[str]:
    text = item.get("title") or item.get("quote") or ""
    words = re.findall(r"[0-9a-zа-я]+", text.lower().replace("ё", "е"))
    stems = set()
    for word in words:
        if word in _STOP or len(word) < 4:
            continue
        stems.add(_stem(word))
    return stems


def _stem(word: str) -> str:
    for ending in _ENDINGS:
        if word.endswith(ending) and len(word) - len(ending) >= 4:
            return word[: -len(ending)]
    return word


def _jaccard(left: set[str], right: set[str]) -> float:
    union = left | right
    if not union:
        return 0.0
    return len(left & right) / len(union)


def _add(alignments: list[dict], relation: str, item_ids: list[str], score: float, note: str, mismatches: list[str]) -> None:
    alignments.append(
        {
            "alignment_id": f"texts-{len(alignments) + 1}",
            "relation": relation,
            "item_ids": item_ids,
            "score": score,
            "note": note,
            "field_mismatches": mismatches,
        }
    )
