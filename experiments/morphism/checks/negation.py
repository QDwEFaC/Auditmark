"""Сверка частицы "не" у связанной пары."""

from __future__ import annotations

import re

from experiments.morphism.checks._common import finding

id = "negation"
name = "Отрицание"
order = 30

_TOKEN = re.compile(r"[а-яё]+", re.I)
_PARTICLE = frozenset({"не", "нет", "без"})


def _polarity(text: str) -> int:
    count = 0
    for token in _TOKEN.findall(text):
        word = token.casefold().replace("ё", "е")
        if word in _PARTICLE:
            count += 1
    return count % 2


def findings(origin: dict, other: dict) -> list[dict]:
    if _polarity(origin["text"]) == _polarity(other["text"]):
        return []
    return [finding(name, 'частица "не" меняет смысл только с одной стороны', origin, other)]
