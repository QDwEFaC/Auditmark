"""Пустой текст закрывающего пункта."""

from __future__ import annotations

import re

from experiments.morphism.checks._common import finding

id = "blank"
name = "Текст"
order = 60


def findings(origin: dict, other: dict) -> list[dict]:
    if other["body"].strip() or re.search(r"[A-Za-zА-Яа-яЁё]", other["title"]):
        return []
    return [finding(
        name,
        "у закрывающего пункта нет текста. Пустая страница не доказывает, что работы не было",
        origin,
        other,
    )]
