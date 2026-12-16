"""Канонические числа, даты и короткие цитаты. Векторы сюда не входят."""

from __future__ import annotations

import re

MONTHS = {
    "январ": 1,
    "феврал": 2,
    "март": 3,
    "апрел": 4,
    "май": 5,
    "мае": 5,
    "мая": 5,
    "июн": 6,
    "июл": 7,
    "август": 8,
    "сентябр": 9,
    "октябр": 10,
    "ноябр": 11,
    "декабр": 12,
}
MONTH_NAME = {
    1: "январь", 2: "февраль", 3: "март", 4: "апрель", 5: "май", 6: "июнь",
    7: "июль", 8: "август", 9: "сентябрь", 10: "октябрь", 11: "ноябрь", 12: "декабрь",
}

FOLD_ID = str.maketrans({
    "О": "0", "о": "0", "O": "0", "o": "0",
    "З": "3", "з": "3",
    "К": "K", "к": "K",
})


def money(raw: str) -> float | None:
    s = raw.replace("\u00a0", "").replace(" ", "")
    if not s:
        return None
    s = s.replace(",", ".")
    if "-" in s and re.fullmatch(r"\d+-\d{2}", s):
        s = s.replace("-", ".")
    if s.count(".") > 1:
        head, tail = s.rsplit(".", 1)
        s = head.replace(".", "") + "." + tail
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def mkey(value: float) -> str:
    return f"{value:.2f}"


def amounts(text: str) -> list[float]:
    found = []
    for raw in re.findall(r"\d{1,3}(?:[ \u00a0]\d{3})+(?:[.,]\d{2})|\d+[.,]\d{2}|\d{5,}", text):
        value = money(raw)
        if value is not None and value >= 100:
            found.append(value)
    return found


def dot_date(text: str) -> str | None:
    match = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", text)
    if not match:
        return None
    return f"{match.group(1)}.{match.group(2)}.{match.group(3)}"


def spoken_date(text: str) -> tuple[int, int, int] | None:
    match = re.search(
        r"[«\"]?(\d{1,2})[»\"]?\s+([а-яё]+)\s+(\d{4})",
        text,
        re.I,
    )
    if not match:
        return None
    stem = match.group(2).lower()
    month = next((n for name, n in MONTHS.items() if stem.startswith(name)), None)
    if month is None:
        return None
    return int(match.group(1)), month, int(match.group(3))


def iso(day: int, month: int, year: int) -> str:
    return f"{day:02d}.{month:02d}.{year}"


def month_of(text: str) -> int | None:
    low = text.lower().replace("ё", "е")
    for stem, number in MONTHS.items():
        if stem in low:
            return number
    return None


def norm_id(raw: str) -> str:
    return re.sub(r"[^0-9A-Z]", "", raw.translate(FOLD_ID).upper())


def clip(text: str, needle: str, radius: int = 180) -> str:
    flat = re.sub(r"\s+", " ", text)
    at = flat.lower().find(needle.lower())
    if at < 0:
        return flat[: radius * 2]
    start = max(0, at - 40)
    return flat[start : at + radius].strip()


def has(text: str, needle: str) -> bool:
    return needle.lower() in re.sub(r"\s+", " ", text).lower()
