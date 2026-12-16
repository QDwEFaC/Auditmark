"""Сверка написанного процента с умножением."""

from __future__ import annotations

import re

from experiments.morphism.checks._common import finding
from experiments.morphism.textutil import amounts, mkey

id = "percent"
name = "Процент"
order = 40

_PERCENT = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")


def _notes(text: str) -> list[str]:
    values = amounts(text)
    if len(values) < 2:
        return []
    notes = []
    for raw in _PERCENT.findall(text):
        percent = float(raw.replace(",", "."))
        if not 0 < percent < 100:
            continue
        best: tuple[float, float, float, float] | None = None
        for base in values:
            expected = round(base * percent / 100, 2)
            for stated in values:
                if stated >= base:
                    continue
                delta = abs(stated - expected)
                if best is None or delta < best[0]:
                    best = (delta, base, stated, expected)
        if best is None:
            continue
        delta, base, stated, expected = best
        if delta <= 1 or delta > max(1.0, expected * 0.25):
            continue
        notes.append(
            f"процент {raw}% от {mkey(base)} дает {mkey(expected)}, написано {mkey(stated)}"
        )
    return notes


def findings(origin: dict, other: dict) -> list[dict]:
    found = []
    for bag in (origin, other):
        for note in _notes(bag["text"]):
            found.append(finding(name, f"{bag['doc']}: {note}", origin, other))
    return found
