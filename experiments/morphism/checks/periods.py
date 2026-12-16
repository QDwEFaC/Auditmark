"""Сверка названных сроков и месяцев у связанной пары."""

from __future__ import annotations

import re

from experiments.morphism.checks._common import finding
from experiments.morphism.textutil import MONTHS, MONTH_NAME

id = "periods"
name = "Сроки"
order = 20

_RANGE = re.compile(r"с\s+(\d{2}\.\d{2}\.\d{4})\s+по\s+(\d{2}\.\d{2}\.\d{4})", re.I)


def _months(text: str) -> set[int]:
    low = text.lower().replace("ё", "е")
    found = set()
    for stem, number in MONTHS.items():
        if re.search(rf"(?<![а-яе]){re.escape(stem)}", low):
            found.add(number)
    return found


def _ranges(text: str) -> list[tuple[str, str]]:
    return [(start, end) for start, end in _RANGE.findall(text)]


def _span_months(ranges: list[tuple[str, str]]) -> set[int]:
    covered: set[int] = set()
    for start, end in ranges:
        month, year = int(start[3:5]), int(start[6:10])
        last_month, last_year = int(end[3:5]), int(end[6:10])
        for _step in range(36):
            covered.add(month)
            if year == last_year and month == last_month:
                break
            month += 1
            if month == 13:
                month = 1
                year += 1
    return covered


def _month_list(numbers: set[int]) -> str:
    return ", ".join(MONTH_NAME[number] for number in sorted(numbers))


def _range_list(ranges: list[tuple[str, str]]) -> str:
    unique = list(dict.fromkeys(ranges))
    return ", ".join(f"{start}-{end}" for start, end in unique)


def _note(left: str, right: str) -> str | None:
    left_ranges = _ranges(left)
    right_ranges = _ranges(right)
    if left_ranges and right_ranges:
        if set(left_ranges) != set(right_ranges):
            return f"срок {_range_list(left_ranges)} против {_range_list(right_ranges)}"
        return None
    left_months = _months(left)
    right_months = _months(right)
    if left_ranges and right_months and not right_months <= _span_months(left_ranges):
        return f"срок {_range_list(left_ranges)} против {_month_list(right_months)}"
    if right_ranges and left_months and not left_months <= _span_months(right_ranges):
        return f"срок {_month_list(left_months)} против {_range_list(right_ranges)}"
    if not left_ranges and not right_ranges and left_months and right_months and left_months != right_months:
        return f"месяц {_month_list(left_months)} и {_month_list(right_months)}"
    return None


def findings(origin: dict, other: dict) -> list[dict]:
    note = _note(origin["text"], other["text"])
    if note is None:
        return []
    return [finding(name, note, origin, other)]
