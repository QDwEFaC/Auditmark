"""Финансовые строки и трудозатраты"""

import re
from builtins import id as block_id

from experiments.morphism.outline import Block

id = "finance"
name = "Финансовые строки"
order = 110
on = False
note = "Суммы, цены, ставки и часы. Для отбора только финансовых строк снимите остальные фильтры."

_SKIP = re.compile(
    r"\b\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b|\b\d{1,2}:\d{2}\b"
    r"|\b(?:с|до|в|по)\s+\d{1,2}\.\d{2}\b"
    r"|(?:\+7|\b8)[ (\-]*\d{3}[ )\-]*\d{3}[ -]*\d{2}[ -]*\d{2}\b"
    r"|(?:№|\bИНН|\bБИК|\bКПП)\s*\d[\d-]*(?: \d{3}\b)*",
    re.I,
)
_VALUE = re.compile(
    r"\d\s*(?:\([^()]{1,150}\)\s*)?(?:[₽$€]|(?:тыс\.?\s*|млн\s*)?"
    r"(?:руб(?:ль|ля|лей)?|RUB|USD|EUR|CNY|юан\w*)\b)"
    r"|\b(?:цена(?: за единицу)?|стоимость|ставка|тариф|сумма|итого|всего к оплате|трудозатраты)\s*[:=-]?\s*\d"
    r"|\d\s*(?:чел[.\s-]*|нормо[ -]?)?(?:ч|час|часа|часов)\b",
    re.I,
)
_TABLE_AMOUNT = re.compile(r"(?<![\w.,])\d+[.,]\d{2}(?!\w|\.\d)|\b\d{1,3}(?:[ \u00a0\u202f]\d{3})+\b")


def keep(vertex: dict) -> bool:
    kind = vertex.get("kind")
    if kind not in {"row", "total", "clause", "cell"}:
        return False
    text = vertex.get("body") or vertex.get("name") or ""
    text = _SKIP.sub("#", text)
    return bool(_VALUE.search(text) or (kind != "clause" and _TABLE_AMOUNT.search(text)))


def sample(roots: list[tuple[bool, Block]]) -> set[int]:
    picked = set()

    def walk(block: Block) -> None:
        selected = keep(vars(block))
        if selected:
            picked.add(block_id(block))
        # Ячейки вытесняют строку из сопоставления, поэтому берем их только при пропуске строки
        for child in block.children:
            if child.kind != "cell" or not selected:
                walk(child)

    for _, root in roots:
        walk(root)
    return picked
