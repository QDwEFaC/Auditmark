"""Функции, которые тесты импортируют напрямую. Фикстуры остаются в conftest."""

from __future__ import annotations

import json
import struct
import zlib
from enum import StrEnum
from pathlib import Path

from types import NoneType, UnionType
from typing import Union, get_args, get_origin, get_type_hints, is_typeddict

ROOT = Path(__file__).resolve().parents[1]
SCH = ROOT / "sch"

CALC_TEXT = "\n".join(
    [
        "Задача 1. Подготовка материалов. Трудоемкость: 12 часов. Ставка: 2000 руб. Стоимость: 30000 руб.",
        "Задача 2. Сопровождение. Трудоемкость: 5 часов. Ставка: 2000 руб. Стоимость: 15000 руб.",
        "Итого: 240000 руб.",
    ]
)
SPEC_TEXT = "\n".join(
    [
        "Задача 3.2. Разработать карту коммуникаций с подписчиком.",
        "Задача 5.4. Передать заказчику исходные макеты рассылки.",
    ]
)
REPORT_TEXT = "Задача 3.2. Подготовлена схема общения с подписной базой."


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def validate(instance, kind: type) -> None:
    """Проверяет объект по типу из contracts.py. Второй схемы у контракта нет."""
    try:
        _check(instance, kind, "$")
    except TypeError as exc:
        raise AssertionError(str(exc)) from exc


def _check(value, kind, path: str) -> None:
    if kind is NoneType:
        if value is not None:
            raise TypeError(f"{path}: ожидался null")
        return
    origin = get_origin(kind)
    if origin in (UnionType, Union):
        errors = []
        for option in get_args(kind):
            try:
                _check(value, option, path)
                return
            except TypeError as exc:
                errors.append(str(exc))
        raise TypeError(f"{path}: значение {value!r} не подходит под {kind}")
    if origin is list:
        if not isinstance(value, list):
            raise TypeError(f"{path}: ожидался список")
        (item_kind,) = get_args(kind)
        for index, item in enumerate(value):
            _check(item, item_kind, f"{path}[{index}]")
        return
    if isinstance(kind, type) and issubclass(kind, StrEnum):
        try:
            kind(value)
        except ValueError as exc:
            raise TypeError(f"{path}: {value!r} нет в {kind.__name__}") from exc
        return
    if is_typeddict(kind):
        if not isinstance(value, dict):
            raise TypeError(f"{path}: ожидался объект")
        hints = get_type_hints(kind)
        extra = sorted(set(value) - set(hints))
        missing = sorted(set(hints) - set(value))
        if extra or missing:
            raise TypeError(f"{path}: лишние {extra}, нет {missing}")
        for key, hint in hints.items():
            _check(value[key], hint, f"{path}.{key}")
        return
    if kind is bool:
        if not isinstance(value, bool):
            raise TypeError(f"{path}: ожидался bool")
        return
    if kind is int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError(f"{path}: ожидалось целое")
        return
    if kind is float:
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise TypeError(f"{path}: ожидалось число")
        return
    if kind is str:
        if not isinstance(value, str):
            raise TypeError(f"{path}: ожидалась строка")
        return
    raise TypeError(f"{path}: неизвестный тип {kind}")


def write_png(path: Path, rgb_rows: list[bytes]) -> None:
    height = len(rgb_rows)
    width = len(rgb_rows[0]) // 3

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw = b"".join(b"\x00" + row for row in rgb_rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(png)


def solid(color: tuple[int, int, int], size: int = 8) -> list[bytes]:
    pixel = bytes(color)
    return [pixel * size for _ in range(size)]
