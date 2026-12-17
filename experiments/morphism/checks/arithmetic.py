"""Проверка стоимости по количеству и цене единицы"""

import json
import re
from decimal import Decimal
from pathlib import Path

from experiments.morphism.checks._common import finding

id = "arithmetic"
name = "Количество × ставка"
order = 15

_THRESHOLDS = Path(__file__).resolve().parents[3] / "sch" / "thresholds.json"
_TOLERANCE = Decimal(str(json.loads(_THRESHOLDS.read_text(encoding="utf-8"))["money_abs_tolerance"]))
_QTY = r"\d+(?:[.,]\d+)?"
_NUMBER = r"\d+(?: \d{3})*"
_AMOUNT = rf"{_NUMBER}(?:[.,]\d{{1,2}})?"
_HOURS = r"(?:ч|час|часа|часов|чел[. -]*ч)\.?"
_FORMULA = re.compile(
    rf"(?<![\w.,])({_QTY})(?:\s*{_HOURS})?\s*(?:[×*хx]|по|[.,]?\s*ставка\s*[:=]?)\s*"
    rf"({_AMOUNT})(?:\s*(?:руб\.?|₽))?\s*(?:=|[.,]?\s*(?:стоимость|итого|сумма)\s*[:=]?)\s*"
    rf"({_AMOUNT})(?!\d|[.,]\d)",
    re.I,
)

# В акте за плановыми значениями может идти вторая тройка с фактическими
_MONEY = rf"{_NUMBER}[.,]\d{{2}}"
_TRIPLE = rf"({_QTY}) ({_MONEY}) ({_MONEY})"
_ROW = re.compile(
    rf"(?:услуга|шт\.?|месяц|мес\.?|кв\. ?м\.?|{_HOURS}) {_TRIPLE}(?: {_TRIPLE}| - - -)?",
    re.I,
)


def _values(item: dict):
    text = item.get("body") or item["text"]
    for line in text.splitlines():
        line = " ".join(line.split())
        for match in _FORMULA.finditer(line):
            yield match.groups()
        if item["kind"] == "row" and (row := _ROW.fullmatch(line)):
            yield row.group(1, 2, 3)
            if row.group(4):
                yield row.group(4, 5, 6)


def findings(origin: dict, other: dict) -> list[dict]:
    found = []
    for item in (origin, other):
        for values in _values(item):
            quantity, rate, cost = (Decimal(v.replace(" ", "").replace(",", ".")) for v in values)
            expected = quantity * rate
            if abs(expected - cost) > _TOLERANCE:
                note = f"{item['doc']}: {quantity} × {rate} = {expected:.2f}, указано {cost:.2f}"
                found.append(finding(name, note, origin, other))
    return found
