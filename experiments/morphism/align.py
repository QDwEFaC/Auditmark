"""Дерево документа и сопоставление с постановкой в несколько проходов.

Вершина - пункт или строка работы. Уверенное ребро ставится по номеру пункта
в позиции пункта, затем по близости названия с той же четностью отрицания.
Количество и сумма сравниваются только вдоль уже поставленного ребра:
соседи одного родителя складываются. Пустой граф не означает, что пункты открыты.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from experiments.morphism.gold import PACKAGES
from experiments.morphism.read import INPUT, OUT, role_of
from experiments.morphism.space import (
    SYNTH,
    Word,
    _bags,
    _cosine,
    _dehyphenate,
    _glue,
    _tokens,
    read_words,
)

POINT_ID = re.compile(r"^\d+(?:\.\d+)+$")
DATE_TOKEN = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{2,4})$")
PARTICLE = ("не", "нет", "без")


@dataclass
class Node:
    document: str
    role: str
    page: int
    point: str
    name: str
    qty: list[float] = field(default_factory=list)
    amounts: list[float] = field(default_factory=list)
    polarity: int = 0
    vector: np.ndarray | None = None

    @property
    def key(self) -> tuple:
        return (self.document, self.page, self.point or self.name[:80])


def _is_date(token: str) -> bool:
    match = DATE_TOKEN.fullmatch(token)
    if match is None:
        return False
    day, month, year = (int(part) for part in match.groups())
    if year < 100:
        year += 2000
    return 1 <= day <= 31 and 1 <= month <= 12 and 2000 <= year <= 2100


def _is_point(token: str) -> bool:
    if not POINT_ID.fullmatch(token) or _is_date(token):
        return False
    parts = [int(part) for part in token.split(".")]
    return all(1 <= part <= 40 for part in parts)


def _polarity(text: str) -> int:
    count = 0
    for token in _tokens(text):
        if token in PARTICLE or (token.startswith("не") and len(token) > 4):
            count += 1
    return count % 2


def _parent(point: str) -> str:
    if "." not in point:
        return ""
    return point.rsplit(".", 1)[0]


def _pages(path: Path) -> list[tuple[int, list[Word]]]:
    try:
        return read_words(path)
    except Exception:
        return []


def _band(words: list[Word], y: float, limit: float = 16) -> list[Word]:
    return [word for word in words if abs(word.y - y) <= limit]


def _facts(words: list[Word], skip_x: float) -> tuple[str, list[float], list[float]]:
    ordered = sorted(words, key=lambda word: word.x)
    numbers = [word for word in ordered if word.value is not None and word.x > skip_x + 4]
    name_limit = min((word.x for word in numbers if word.kind == "decimal"), default=10**9)
    name = " ".join(word.text for word in ordered if word.kind == "word" and word.x < name_limit)
    money_words = [word for word in numbers if word.kind == "decimal" and word.value >= 1]
    money_words.sort(key=lambda word: word.x)
    # Номер страницы стоит правее последней суммы и количеством не является.
    limit = money_words[-1].x if money_words else 10**9
    integers = [
        word for word in numbers
        if word.kind == "integer" and 90 < word.x < limit and 0 < word.value < 100
    ]
    integers.sort(key=lambda word: word.x)
    qty = [integers[-1].value] if integers else []
    money = [money_words[-1].value] if money_words else []
    return name, qty, money


def nodes_of(document: str, role: str, path: Path) -> list[Node]:
    found: list[Node] = []
    seen: set[tuple] = set()
    for number, raw in _pages(path):
        words = _dehyphenate(_glue(raw))
        point_words = [word for word in words if _is_point(word.text)]
        used_y: set[int] = set()
        for mark in point_words:
            name, qty, amounts = _facts(_band(words, mark.y, 3), mark.x)
            if len(_tokens(name)) < 2:
                above = [word for word in words if word.kind == "word" and 0 < mark.y - word.y <= 16]
                if above:
                    line = max(word.y for word in above)
                    above = [word for word in above if abs(word.y - line) <= 2]
                    name = (" ".join(word.text for word in sorted(above, key=lambda word: word.x)) + " " + name).strip()
            if len(_tokens(name)) < 2 and not qty and not amounts:
                continue
            key = (number, mark.text)
            if key in seen:
                continue
            seen.add(key)
            used_y.add(int(round(mark.y)))
            found.append(Node(document, role, number, mark.text, name, qty, amounts, _polarity(name)))
        seen_row: set[int] = set()
        for word in words:
            if word.kind != "decimal":
                continue
            y = int(round(word.y))
            if y in seen_row or any(abs(y - used) <= 16 for used in used_y):
                continue
            seen_row.add(y)
            name, qty, amounts = _facts(_band(words, word.y), 0)
            if len(_tokens(name)) < 2 or not amounts:
                continue
            found.append(Node(document, role, number, "", name, qty, amounts, _polarity(name)))
    return found


def _edges(nodes: list[Node]) -> list[tuple[int, int, str, float]]:
    edges: list[tuple[int, int, str, float]] = []
    for left in range(len(nodes)):
        for right in range(left + 1, len(nodes)):
            one, two = nodes[left], nodes[right]
            if one.document == two.document or one.polarity != two.polarity:
                continue
            if one.point and two.point and one.point == two.point:
                edges.append((left, right, "id", 1.0))
    vectors = [node.vector for node in nodes]
    for left, node in enumerate(nodes):
        if node.point or vectors[left] is None:
            continue
        marks = set(re.findall(r"\b[A-Za-z]\b", node.name))
        scored = []
        for right, other in enumerate(nodes):
            if right == left or other.document == node.document or vectors[right] is None:
                continue
            if node.polarity != other.polarity or not other.point:
                continue
            if marks and not marks & set(re.findall(r"\b[A-Za-z]\b", other.name)):
                continue
            score = _cosine(vectors[left], vectors[right])
            if score >= 0.9:
                scored.append((score, right))
        if not scored:
            continue
        scored.sort(reverse=True)
        top_score, top_index = scored[0]
        family = _parent(nodes[top_index].point)
        chosen = [(top_score, top_index)]
        for score, index in scored[1:]:
            if top_score - score > 0.04:
                break
            other = nodes[index]
            same_parent = other.document == nodes[top_index].document and _parent(other.point) == family
            same_mark = not marks or bool(marks & set(re.findall(r"\b[A-Za-z]\b", other.name)))
            if same_parent and same_mark:
                chosen.append((score, index))
            else:
                chosen = []
                break
        for score, index in chosen:
            edges.append((left, index, "name", round(score, 4)))
    edges.extend(_siblings(nodes, edges))
    return edges


def _siblings(nodes: list[Node], edges: list[tuple[int, int, str, float]]) -> list[tuple[int, int, str, float]]:
    """Сосед того же родителя получает ребро, если один из соседей уже связан уверенно."""
    linked: dict[int, set[int]] = defaultdict(set)
    for left, right, _kind, _score in edges:
        linked[left].add(right)
        linked[right].add(left)
    by_parent: dict[tuple, list[int]] = defaultdict(list)
    for index, node in enumerate(nodes):
        if node.point:
            by_parent[(node.document, _parent(node.point))].append(index)
    extra = []
    seen = {(min(left, right), max(left, right)) for left, right, _kind, _score in edges}
    for index, node in enumerate(nodes):
        if not node.point:
            continue
        for sibling in by_parent.get((node.document, _parent(node.point)), []):
            if sibling == index or nodes[sibling].point == node.point:
                continue
            for other in linked.get(index, ()):
                pair = (min(sibling, other), max(sibling, other))
                if pair in seen or nodes[sibling].polarity != nodes[other].polarity:
                    continue
                if nodes[sibling].vector is None or nodes[other].vector is None:
                    continue
                score = _cosine(nodes[sibling].vector, nodes[other].vector)
                marks = set(re.findall(r"\b[A-Za-z]\b", nodes[other].name))
                if marks and not marks & set(re.findall(r"\b[A-Za-z]\b", nodes[sibling].name)):
                    continue
                if score < 0.9:
                    continue
                if nodes[sibling].point and nodes[other].point and nodes[sibling].point != nodes[other].point:
                    continue
                extra.append((sibling, other, "neighbor", round(score, 4)))
                seen.add(pair)
    return extra


def _components(count: int, edges: list[tuple[int, int, str, float]]) -> list[list[int]]:
    parent = list(range(count))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for left, right, _kind, _score in edges:
        parent[find(right)] = find(left)
    groups: dict[int, list[int]] = defaultdict(list)
    for index in range(count):
        groups[find(index)].append(index)
    return [group for group in groups.values() if len(group) > 1]


def _sum_side(nodes: list[Node]) -> tuple[float, float]:
    qty = sum(sum(node.qty) for node in nodes)
    amount = sum(sum(node.amounts) for node in nodes)
    return qty, amount


def _coboundaries(nodes: list[Node], edges: list[tuple[int, int, str, float]]) -> list[dict]:
    found = []
    for group in _components(len(nodes), edges):
        by_doc: dict[str, list[Node]] = defaultdict(list)
        for index in group:
            by_doc[nodes[index].document].append(nodes[index])
        if len(by_doc) < 2:
            continue
        names = list(by_doc)
        for left in range(len(names)):
            for right in range(left + 1, len(names)):
                one, two = by_doc[names[left]], by_doc[names[right]]
                left_qty, left_amount = _sum_side(one)
                right_qty, right_amount = _sum_side(two)
                title = max((node.name for node in one + two), key=len)[:80]
                point = next((node.point for node in one + two if node.point), "")
                if left_qty and right_qty and abs(left_qty - right_qty) > 0:
                    found.append({
                        "kind": "qty",
                        "point": point,
                        "name": title,
                        "left": {"document": names[left], "value": left_qty},
                        "right": {"document": names[right], "value": right_qty},
                        "delta": abs(left_qty - right_qty),
                    })
                if left_amount and right_amount and abs(left_amount - right_amount) > 1:
                    found.append({
                        "kind": "amount",
                        "point": point,
                        "name": title,
                        "left": {"document": names[left], "value": round(left_amount, 2)},
                        "right": {"document": names[right], "value": round(right_amount, 2)},
                        "delta": round(abs(left_amount - right_amount), 2),
                    })
    return found


def _coverage(nodes: list[Node], edges: list[tuple[int, int, str, float]]) -> dict:
    base_nodes = [node for node in nodes if node.role == "substantive" and node.point]
    base = "substantive" if base_nodes else ""
    if not base:
        return {"base": None, "open": [], "covered": [], "reason": "постановка не прочитана"}
    linked = {nodes[index].point for left, right, _kind, _score in edges for index in (left, right) if nodes[index].role != "substantive" and nodes[index].point}
    # Ребро по номеру: пункт постановки закрыт, если тот же номер есть у другого документа в ребре.
    base_ids = {node.point for node in base_nodes}
    closed = set()
    for left, right, _kind, _score in edges:
        one, two = nodes[left], nodes[right]
        if one.point and one.point == two.point:
            if one.role == "substantive" or two.role == "substantive":
                closed.add(one.point)
        if one.role == "substantive" and one.point and two.point == one.point:
            closed.add(one.point)
        if two.role == "substantive" and two.point and one.point == two.point:
            closed.add(two.point)
    closed &= base_ids
    # Сосед, связанный через родителя, тоже закрывает номер.
    for left, right, kind, _score in edges:
        if kind == "id":
            continue
        for index in (left, right):
            if nodes[index].role == "substantive" and nodes[index].point:
                closed.add(nodes[index].point)
    return {
        "base": base,
        "covered": sorted(closed),
        "open": sorted(base_ids - closed),
    }


def align_package(package: str, paths: list[tuple[str, Path]]) -> dict:
    nodes: list[Node] = []
    for role, path in paths:
        nodes.extend(nodes_of(path.name, role, path))
    if not nodes:
        return {"id": package, "nodes": 0, "edges": [], "coboundaries": [], "coverage": {"base": None, "open": [], "covered": [], "reason": "постановка не прочитана"}}
    vectors = _bags([node.name for node in nodes])
    empty = np.zeros(next(iter(vectors.values())).shape) if vectors else np.zeros(8)
    for node in nodes:
        node.vector = vectors.get(node.name, empty)
    edges = _edges(nodes)
    coverage = _coverage(nodes, edges)
    readable = any(node.role == "substantive" for node in nodes)
    if not readable:
        coverage = {"base": None, "open": [], "covered": [], "reason": "постановка не прочитана"}
    return {
        "id": package,
        "nodes": len(nodes),
        "points": len([node for node in nodes if node.point]),
        "edges": [
            {
                "kind": kind,
                "score": score,
                "left": {"document": nodes[left].document, "point": nodes[left].point, "name": nodes[left].name[:60]},
                "right": {"document": nodes[right].document, "point": nodes[right].point, "name": nodes[right].name[:60]},
            }
            for left, right, kind, score in edges
        ],
        "coverage": coverage,
        "coboundaries": _coboundaries(nodes, edges),
    }


def packages() -> list[tuple[str, list[tuple[str, Path]]]]:
    found = []
    if SYNTH.exists():
        for folder in sorted(path for path in SYNTH.iterdir() if path.is_dir()):
            found.append((folder.name, [(role_of(path.name), path) for path in sorted(folder.glob("*.pdf"))]))
    for spec in PACKAGES:
        folder = INPUT / spec["folder"]
        paths = [(role_of(path.name), path) for path in sorted(folder.glob("*.pdf"))]
        contract = INPUT / spec["contract"]
        if contract.exists():
            paths.append(("contract", contract))
        found.append((spec["id"], paths))
    return found


def main() -> None:
    report = [align_package(package, paths) for package, paths in packages()]
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "align.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    edges = sum(len(item["edges"]) for item in report)
    bounds = sum(len(item["coboundaries"]) for item in report)
    print("packages", len(report), "edges", edges, "coboundaries", bounds, "->", path)


if __name__ == "__main__":
    main()
