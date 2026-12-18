"""Какие вершины дерева вообще требуют сверки.

Позиция с номером, итог и лист подтверждающего документа закрываются другим
файлом. Раздел только держит путь. Норма договора, приложение, которое не
повторяет позиции, подписи, рисунок и шапка бланка сверки не требуют.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from experiments.morphism.outline import Block

_POSITION = re.compile(r"^\d+(?:\.\d+)*$")
_WORD = re.compile(r"[А-Яа-яЁё]{4,}")


@dataclass(frozen=True)
class Duty:
    role: str
    sign: str
    note: str


POINT_ROW = Duty("point", "row", "К сверке: позиция с номером.")
POINT_TOTAL = Duty("point", "total", "К сверке: итог.")
POINT_CLAUSE = Duty("point", "clause", "К сверке: пункт, который закрывает другой документ.")
POINT_PAGE = Duty("point", "page", "К сверке: лист. Текст рисунка не читается, страница остается.")
SHELF = Duty("shelf", "shelf", "Раздел. Сам не сверяется и держит путь к пунктам.")
SKIP_NORM = Duty("skip", "norm", "Не сверяется: норма договора, ее не закрывают построчно.")
SKIP_APPENDIX = Duty("skip", "appendix", "Не сверяется: приложение не повторяет позиции.")
SKIP_IMAGE = Duty("skip", "image", "Не сверяется: рисунок.")
SKIP_SIGNS = Duty("skip", "signature", "Не сверяется: подписи.")
SKIP_HEADER = Duty("skip", "header", "Не сверяется: шапка бланка без номера позиции.")
SKIP_CELL = Duty("skip", "cell", "Не сверяется: ячейка внутри строки.")


def _anchor(name: str) -> bool:
    folded = name.casefold().replace("ё", "е")
    return "договор" in folded or "дополнен" in folded


def _stems(text: str) -> set[str]:
    return {word.casefold().replace("ё", "е")[:6] for word in _WORD.findall(text or "")}


def _positions(root: Block) -> list[set[str]]:
    found: list[set[str]] = []

    def walk(block: Block) -> None:
        if block.kind == "row" and _POSITION.match((block.point or "").strip()):
            stems = _stems(block.name)
            if len(stems) >= 2:
                found.append(stems)
        for child in block.children:
            walk(child)

    walk(root)
    return found


def _covers(text: str, row: set[str]) -> bool:
    if len(row) < 2:
        return False
    return len(_stems(text) & row) * 3 >= len(row) * 2


def _specification(root: Block, positions: list[set[str]]) -> set[int]:
    """Приложение, в котором хотя бы один пункт повторяет название позиции."""
    found: set[int] = set()

    def clauses(block: Block) -> list[Block]:
        own = [block] if block.kind == "clause" else []
        for child in block.children:
            own.extend(clauses(child))
        return own

    def walk(block: Block) -> None:
        if block.kind == "part" and positions:
            for clause in clauses(block):
                blob = f"{clause.point} {clause.name}"
                if any(_covers(blob, row) for row in positions):
                    found.add(id(block))
                    break
        for child in block.children:
            walk(child)

    walk(root)
    return found


def _leaves(block: Block) -> list[Block]:
    if not block.children:
        return [block]
    found: list[Block] = []
    for child in block.children:
        found.extend(_leaves(child))
    return found


def _image_page(block: Block) -> bool:
    leaves = _leaves(block)
    return bool(leaves) and all(leaf.kind == "image" for leaf in leaves)


def assign(documents: list[tuple[str | bool, Block]]) -> dict[int, Duty]:
    positions: list[set[str]] = []
    for _name, root in documents:
        positions.extend(_positions(root))
    marked: dict[int, Duty] = {}
    for name, root in documents:
        source = name if isinstance(name, bool) else _anchor(name)
        specs = _specification(root, positions) if source else set()
        _mark(root, source, specs, False, False, marked)
    return marked


def _mark(
    block: Block,
    anchor: bool,
    specs: set[int],
    under_part: bool,
    inside_spec: bool,
    marked: dict[int, Duty],
) -> None:
    if block.kind == "part":
        under_part = True
        if id(block) in specs:
            inside_spec = True
    for child in block.children:
        _mark(child, anchor, specs, under_part, inside_spec, marked)
    marked[id(block)] = _duty(block, anchor, under_part, inside_spec)


def _duty(block: Block, anchor: bool, under_part: bool, inside_spec: bool) -> Duty:
    if block.kind == "doc":
        return SHELF
    if block.kind in {"table", "columns"}:
        return SHELF
    if block.kind in {"cell", "column"}:
        return SKIP_CELL
    if block.kind == "image":
        return SKIP_IMAGE
    if block.kind == "section":
        return SKIP_SIGNS
    if block.kind == "part":
        if not block.children or _image_page(block):
            return POINT_PAGE
        return SHELF
    if block.kind == "total":
        return POINT_TOTAL
    if block.kind == "row":
        if _POSITION.match((block.point or "").strip()):
            return POINT_ROW
        return SKIP_HEADER
    if block.kind == "clause":
        if block.children:
            return SHELF
        if not anchor or inside_spec:
            return POINT_CLAUSE
        if under_part:
            return SKIP_APPENDIX
        return SKIP_NORM
    if block.children:
        return SHELF
    return SKIP_NORM


def shown_ids(marked: dict[int, Duty], roots: list[Block]) -> set[int]:
    """Пункты сверки и разделы на пути к ним. Корень файла остается всегда."""
    show: set[int] = set()

    def walk(block: Block) -> bool:
        child_hit = False
        for child in block.children:
            if walk(child):
                child_hit = True
        duty = marked[id(block)]
        keep = duty.role == "point" or block.kind == "doc" or child_hit
        if keep:
            show.add(id(block))
        return keep

    for root in roots:
        walk(root)
    return show
