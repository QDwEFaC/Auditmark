"""Невозможное время суток в тексте связанной пары."""

from __future__ import annotations

import re

from experiments.morphism.checks._common import finding

id = "clock"
name = "Аномалия"
order = 50

_CLOCK = re.compile(r"(?<!\d)(\d{1,2}):(\d{2,3})(?!\d)")


def findings(origin: dict, other: dict) -> list[dict]:
    found = []
    for bag in (origin, other):
        seen: list[str] = []
        for hour, minute in _CLOCK.findall(bag["text"]):
            if int(hour) <= 23 and int(minute) <= 59 and len(minute) == 2:
                continue
            mark = f"{hour}:{minute}"
            if mark in seen:
                continue
            seen.append(mark)
            found.append(finding(name, f"{bag['doc']}: время {mark} не бывает", origin, other))
    return found
