"""Связь по общим основам слов."""

from __future__ import annotations

import math
import re
from collections import Counter

id = "stems"
name = "Основы слов"
order = 10

_WORD = re.compile(r"[а-яё]{4,}", re.I)
_SKIP = frozenset({
    "для", "при", "без", "над", "под", "про", "это", "или", "как", "так",
    "уже", "еще", "ещё", "если", "тоже", "чтобы", "между", "после", "перед",
    "через", "только", "также", "этот", "эта", "эти", "том", "числе", "быть",
    "будет", "были", "было", "может", "можно", "нельзя", "всего", "итого",
})
_ENDINGS = (
    "иями", "ями", "ами", "ого", "ему", "ому", "ыми", "ими", "ых", "их",
    "ая", "яя", "ое", "ее", "ые", "ие", "ой", "ый", "ий", "ою", "ею",
    "ов", "ев", "ам", "ям", "ах", "ях", "ом", "ем", "ую", "юю",
    "а", "я", "ы", "и", "у", "ю", "е", "о",
)


def _stem(word: str) -> str:
    token = word.casefold().replace("ё", "е")
    if token in _SKIP or len(token) < 4:
        return ""
    for ending in _ENDINGS:
        if len(token) - len(ending) >= 4 and token.endswith(ending):
            return token[: -len(ending)]
    return token


def _stems(text: str) -> set[str]:
    found = set()
    for word in _WORD.findall(text):
        stem = _stem(word)
        if len(stem) >= 4:
            found.add(stem)
    return found


def _idf(bags: list[set[str]]) -> dict[str, float]:
    counts: Counter[str] = Counter()
    for bag in bags:
        counts.update(bag)
    total = max(len(bags), 1)
    return {stem: 1 / (1 + math.log(1 + count / total)) for stem, count in counts.items()}


def _overlap(left: set[str], right: set[str], weight: dict[str, float]) -> float:
    shared = left & right
    if len(shared) < 2:
        return 0.0
    score = sum(weight.get(stem, 1.0) for stem in shared)
    smaller = min(
        sum(weight.get(stem, 1.0) for stem in left),
        sum(weight.get(stem, 1.0) for stem in right),
    )
    if smaller <= 0:
        return 0.0
    return min(1.0, score / smaller)


def links(left: list[dict], right: list[dict]) -> list[dict]:
    source = [(bag, _stems(bag["text"])) for bag in left]
    confirm = [(bag, _stems(bag["text"])) for bag in right]
    weight = _idf([stems for _bag, stems in source + confirm])
    found = []
    for origin, origin_stems in source:
        if len(origin_stems) < 2:
            continue
        for other, other_stems in confirm:
            strength = _overlap(origin_stems, other_stems, weight)
            if strength > 0:
                found.append({
                    "source": origin["id"],
                    "target": other["id"],
                    "strength": round(strength, 3),
                })
    return found
