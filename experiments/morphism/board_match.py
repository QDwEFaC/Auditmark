"""Сила связи между листьями исходных и подтверждающих документов.

Алгоритмы читаются как плагины. Исходные документы - левая половина
(договор и дополнение), подтверждающие - правая. Связь показывается,
если взвешенная сила не ниже порога.
"""

from __future__ import annotations

from experiments.morphism.plugins import by_id, configure_agent, registry

THRESHOLD = 0.75
LANE = 320
_LEAVES = frozenset({"clause", "row", "total", "cell"})


def algorithms() -> list[dict[str, str]]:
    return [{"id": item.id, "name": item.name} for item in registry()]


def _leaves(docs: list, cells: bool, points: bool = False, filters: frozenset[str] | None = None) -> tuple[list[dict], list[dict]]:
    from experiments.morphism.board import _forest

    nodes, _links, details = _forest(docs, cells, points, filters)
    parents = {node["parent"] for node in nodes if node["parent"]}
    left: list[dict] = []
    right: list[dict] = []
    for node in nodes:
        if node["id"] in parents or node["kind"] not in _LEAVES:
            continue
        detail = details[node["id"]]
        text = f"{detail['title']}\n{detail['body']}"
        bag = {
            "id": node["id"],
            "side": node["side"],
            "text": text,
            "title": detail["title"],
            "page": detail["page"],
            "kind": node["kind"],
            "body": detail["body"],
            "doc": docs[node["doc"]].name,
        }
        if node["side"] == "left":
            left.append(bag)
        elif node["side"] == "right":
            right.append(bag)
    return left, right


def parse_weights(raw: object) -> dict[str, float]:
    if not isinstance(raw, dict) or not raw:
        raise ValueError("нужен алгоритм")
    known = by_id()
    cleaned: dict[str, float] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or key not in known:
            raise ValueError("нет такого алгоритма")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("вес должен быть числом")
        if value < 0:
            raise ValueError("вес не может быть отрицательным")
        cleaned[key] = float(value)
    total = sum(cleaned.values())
    if total <= 0:
        raise ValueError("сумма весов должна быть больше нуля")
    return {key: value / total for key, value in cleaned.items()}


def parse_threshold(raw: object) -> float:
    if raw is None:
        return THRESHOLD
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ValueError("порог должен быть числом")
    value = float(raw)
    if value < 0 or value > 1:
        raise ValueError("порог от 0 до 1")
    return value


def vote(
    docs: list,
    cells: bool,
    weights: dict[str, float],
    points: bool = False,
    threshold: float = THRESHOLD,
    filters: frozenset[str] | None = None,
    agent: dict | None = None,
    progress=None,
) -> dict:
    """Взвешенная сумма сил. Порог применяется уже к итогу голосования."""
    configure_agent(agent)
    left, right = _leaves(docs, cells, points, filters)
    engines = by_id()
    ballots = {}
    for name in weights:
        if progress is not None:
            progress(name)
        ballots[name] = {
            (link["source"], link["target"]): link["strength"]
            for link in engines[name].links(left, right)
        }
    keys: set[tuple[str, str]] = set()
    for ballot in ballots.values():
        keys.update(ballot)
    links = []
    for source, target in keys:
        parts = {name: ballots[name].get((source, target), 0.0) for name in weights}
        strength = sum(weights[name] * parts[name] for name in weights)
        if strength + 1e-9 < threshold:
            continue
        links.append({
            "source": source,
            "target": target,
            "strength": round(min(1.0, strength), 3),
            "votes": {name: round(parts[name], 3) for name in weights},
        })
    links.sort(key=lambda item: item["strength"], reverse=True)
    return {
        "threshold": threshold,
        "lane": LANE,
        "weights": {name: round(weights[name], 3) for name in weights},
        "links": links,
    }
