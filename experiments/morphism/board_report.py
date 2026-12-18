"""Отчет по уже связанным пунктам.

Сопоставление решает, какие листья сравнивать. Проверки - отдельные плагины,
и отчет вызывает только отмеченные.
"""

from __future__ import annotations

from experiments.morphism.board_match import THRESHOLD, _leaves, vote
from experiments.morphism.checks import by_id, registry


def review(
    docs: list,
    cells: bool,
    weights: dict[str, float],
    checks: list[str] | None,
    points: bool = False,
    threshold: float = THRESHOLD,
    filters: frozenset[str] | None = None,
    agent: dict | None = None,
    progress=None,
    on_check=None,
) -> dict:
    voted = vote(docs, cells, weights, points, threshold, filters, agent, progress=progress)
    known = by_id()
    if checks is None:
        selected = registry()
    else:
        missing = [item for item in checks if item not in known]
        if missing:
            raise ValueError("нет такой проверки")
        selected = [known[item] for item in checks]
    left, right = _leaves(docs, cells, points, filters)
    index = {bag["id"]: bag for bag in left + right}
    order = {item.name: item.order for item in selected}
    findings = []
    for check in selected:
        if on_check is not None:
            on_check(check.id)
        for link in voted["links"]:
            origin = index.get(link["source"])
            other = index.get(link["target"])
            if origin is None or other is None:
                continue
            findings.extend(check.findings(origin, other))
    findings.sort(key=lambda item: (
        order.get(item["check"], 99),
        item["sourceTitle"],
        item["targetTitle"],
        item["note"],
    ))
    return {
        "match": voted,
        "links": len(voted["links"]),
        "threshold": voted["threshold"],
        "weights": voted["weights"],
        "checks": [item.id for item in selected],
        "findings": findings,
    }
