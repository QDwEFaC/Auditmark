"""Строка бланка без номера позиции."""

id = "header"
name = "Шапка бланка"
order = 70
note = "Шапка бланка без номера позиции."


def keep(vertex: dict) -> bool:
    return vertex.get("sign") == "header"
