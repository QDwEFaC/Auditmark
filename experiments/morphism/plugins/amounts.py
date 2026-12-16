"""Связь по общим суммам."""

from __future__ import annotations

from collections import Counter

from experiments.morphism.textutil import amounts

id = "amounts"
name = "Суммы"
order = 20


def links(left: list[dict], right: list[dict]) -> list[dict]:
    source = [(bag, set(amounts(bag["text"]))) for bag in left]
    confirm = [(bag, set(amounts(bag["text"]))) for bag in right]
    left_df: Counter[float] = Counter()
    right_df: Counter[float] = Counter()
    for _bag, values in source:
        left_df.update(values)
    for _bag, values in confirm:
        right_df.update(values)
    found = []
    for origin, origin_values in source:
        if not origin_values:
            continue
        for other, other_values in confirm:
            shared = origin_values & other_values
            if not shared:
                continue
            strength = max(
                1 / max(left_df[value], right_df[value])
                for value in shared
            )
            if strength > 0:
                found.append({
                    "source": origin["id"],
                    "target": other["id"],
                    "strength": round(min(1.0, strength), 3),
                })
    return found
