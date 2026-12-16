"""Сверка количеств и сумм у связанной пары."""

from __future__ import annotations

import re

from experiments.morphism.checks._common import finding
from experiments.morphism.textutil import amounts, mkey

id = "calculation"
name = "Калькуляция"
order = 10

_CALC = frozenset({"row", "cell", "total"})


def _counts(text: str) -> set[int]:
    stripped = re.sub(r"№\s*[0-9A-Za-zА-Яа-я\-]+", " ", text)
    stripped = re.sub(r"\d{1,2}:\d{2,3}", " ", stripped)
    stripped = re.sub(r"\d{1,3}(?:[ \u00a0]\d{3})+(?:[.,]\d{2})?|\d+[.,]\d{2}", " ", stripped)
    stripped = re.sub(r"\d{2}\.\d{2}\.\d{4}", " ", stripped)
    stripped = re.sub(r"\b(?:19|20)\d{2}\b", " ", stripped)
    stripped = re.sub(r"\d+(?:\.\d+)+", " ", stripped)
    stripped = re.sub(r"\d+-[а-яё]", " ", stripped, flags=re.I)
    found = set()
    for raw in re.findall(r"(?<!\d)(\d{1,4})(?!\d)", stripped):
        number = int(raw)
        if 1 <= number <= 9999:
            found.add(number)
    return found


def _unmatched(left: list[float], right: list[float]) -> list[float]:
    seen: list[float] = []
    for value in left:
        if any(abs(value - other) <= 1 for other in right):
            continue
        if any(abs(value - other) <= 0.001 for other in seen):
            continue
        seen.append(value)
    return seen


def _money_list(values: list[float]) -> str:
    return ", ".join(mkey(value) for value in values)


def _count_list(values: set[int]) -> str:
    return ", ".join(str(value) for value in sorted(values))


def findings(origin: dict, other: dict) -> list[dict]:
    if origin["kind"] not in _CALC and other["kind"] not in _CALC:
        return []
    found = []
    left_counts = _counts(origin["text"])
    right_counts = _counts(other["text"])
    only_left = left_counts - right_counts
    only_right = right_counts - left_counts
    if only_left or only_right:
        if only_left and only_right:
            note = f"количества {_count_list(only_left)} и {_count_list(only_right)}"
        elif only_left:
            note = f"количество {_count_list(only_left)} есть только в источнике"
        else:
            note = f"количество {_count_list(only_right)} есть только в закрывающем пункте"
        found.append(finding(name, note, origin, other))
    left_amounts = amounts(origin["text"])
    right_amounts = amounts(other["text"])
    if left_amounts and right_amounts:
        lost = _unmatched(left_amounts, right_amounts)
        extra = _unmatched(right_amounts, left_amounts)
        if lost or extra:
            sides = [side for side in (_money_list(lost), _money_list(extra)) if side]
            found.append(finding(name, "суммы без пары: " + " и ".join(sides), origin, other))
    return found
