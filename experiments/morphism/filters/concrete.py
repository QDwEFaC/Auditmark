"""Пять пунктов жесткой конкретики и десять листьев подтверждения.

Берутся прямые разделы корня установочного документа, в названии которых
есть перечень, услуги, товары, работы, номенклатура или спецификация.
Из их листьев один раз выбираются пять. Из подтверждающих документов
один раз выбираются десять листьев. Вместе это 50 пар.
Жребий фиксирован, чтобы метрика не прыгала между пересчетами.
Остальные фильтры при этом лучше снять: вершина остается, если ее
принял хотя бы один отмеченный фильтр.
"""

from __future__ import annotations

import random
from builtins import id as block_id

from experiments.morphism.outline import Block

id = "concrete"
name = "5 пунктов"
order = 90
on = False
note = (
    "5 пунктов из корня установочного документа: перечень, услуги, товары, "
    "работы, номенклатура, спецификация. В подтверждающих 10 листьев, всего 50 пар. "
    "Набор один и тот же при каждом пересчете. Снимите остальные фильтры."
)

_MARKS = ("перечень", "услуг", "товар", "работ", "номенклатур", "спецификац")
_LEFT = 5
_RIGHT = 10
_SEED = 5


def keep(vertex: dict) -> bool:
    return False


def sample(roots: list[tuple[bool, Block]]) -> set[int]:
    left: list[Block] = []
    right: list[Block] = []
    for anchor, root in roots:
        if anchor:
            left.extend(_spec_leaves(root))
        else:
            right.extend(_content_leaves(root))
    picked = _draw(left, _LEFT, _SEED) + _draw(right, _RIGHT, _SEED + 1)
    return {block_id(block) for block in picked}


def _heading(block: Block) -> str:
    return f"{block.point} {block.name}".casefold().replace("ё", "е")


def _concrete(block: Block) -> bool:
    text = _heading(block)
    return any(mark in text for mark in _MARKS)


def _content_leaf(block: Block) -> bool:
    if block.kind not in {"clause", "row", "total"}:
        return False
    return not block.children or all(child.kind == "cell" for child in block.children)


def _content_leaves(block: Block) -> list[Block]:
    if _content_leaf(block):
        return [block]
    found: list[Block] = []
    for child in block.children:
        found.extend(_content_leaves(child))
    return found


def _spec_leaves(root: Block) -> list[Block]:
    found: list[Block] = []
    for child in root.children:
        if not _concrete(child):
            continue
        found.extend(_content_leaves(child))
    return found


def _draw(blocks: list[Block], count: int, seed: int) -> list[Block]:
    ordered = sorted(blocks, key=lambda block: (block.page or 0, block.point or "", block.name or "", block.body or ""))
    if len(ordered) <= count:
        return ordered
    return random.Random(seed).sample(ordered, count)
